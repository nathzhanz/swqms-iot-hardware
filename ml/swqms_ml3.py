"""
SWQMS ML v3  --  persen air tercemar + prediksi waktu + 3 notifikasi
  ML1  Multilinear Regression : persen tercemar f  (+ sisa menit ke 90% dari f dan debit, rumus CSTR)
  ML2  Decision Tree          : jenis kondisi air (dari v2)  -> jadi "gerbang" notifikasi
  Pembanding: Random Forest
Fisika (CSTR): tandon V liter, air masuk Q mL/s membawa TDS Cin. f(t) = 1 - exp(-k t), k = Q/V.
  f = bagian air di tandon yang sudah berasal dari sumber pencemar (0..100%).
Jalankan:  python swqms_ml3.py      (butuh numpy pandas scikit-learn)
"""
import json, math, pickle, time
import numpy as np, pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.ensemble import RandomForestRegressor
from sklearn.tree import DecisionTreeClassifier
from sklearn.model_selection import GroupShuffleSplit
import swqms_ml2 as M

# ===== THRESHOLD NOTIFIKASI (ubah di sini) =====
P_LEVEL = (0.10, 0.50, 0.90)   # HATI-HATI 10%, WASPADA 50%, BAHAYA 90%   [kebijakan proyek]
PERSIST = 2                    # harus terpenuhi 2 jendela berturut-turut   [tahan noise, tapi tidak telat]
CALM_RESET = 5                 # 5 jendela NORMAL berturut-turut -> notifikasi di-reset
ALPHA = 0.1                    # kecepatan baseline mengikuti TDS saat NORMAL
V = M.V_TANK_L
rng = M.rng

# ---------- simulasi satu run intrusi dengan kebenaran f(t) ----------
def run_intrusi(n=140):
    t = np.arange(n)*M.DT_S; c0 = rng.uniform(90, 300); sig = rng.uniform(1, 8)
    cin = rng.uniform(c0+250, 1500); qb = rng.uniform(8, 40); k = qb/1000/V
    q = np.clip(qb+rng.normal(0, .6, n), 1, None); onset = int(rng.integers(18, 34)); ton = t[onset]
    c = np.where(t < ton, c0, cin+(c0-cin)*np.exp(-k*(t-ton)))
    f = np.where(t < ton, 0.0, 1-np.exp(-k*(t-ton)))
    ph = rng.uniform(6.8, 7.8)+rng.normal(0, .04, n); suhu = np.full(n, rng.uniform(25, 31))
    return dict(t=t, tds=c+rng.normal(0, sig, n), ph=ph, suhu=suhu, q=q, f=f, k=k, ton=ton, onset=onset)

# ---------- fitur ML1 (linear dalam koefisien: semua dalam log) ----------
FIT3 = ["a=ln(TDS-baseline)", "b=ln(slope ppm/mnt)", "c=ln(debit mL/s)", "curv", "a*a", "b*b", "a*b", "c*c", "a*c", "b*c"]
def fitur3(F, base):
    """10 fitur untuk MLR. Tetap 'linear dalam koefisien' (multilinear regression), suku kuadrat/silang menangkap lengkung fisika."""
    delta = np.clip(F[:, 0]-base, 1, None); sl = np.clip(F[:, 1], 0.01, None); q = np.clip(F[:, 8], 1, None)
    a, b, c = np.log(delta), np.log(sl), np.log(q)
    return np.column_stack([a, b, c, F[:, 2], a*a, b*b, a*b, c*c, a*c, b*c])

def sisa_menit(fh, debit, p=0.90):
    """Fisika CSTR: sisa menit sampai persen tercemar = p, dari f sekarang dan k = Q/V."""
    k = np.clip(debit, 1, None)/1000.0/V
    return np.clip(np.log(np.clip(1-fh, 1e-3, 1)/(1-p))/k/60.0, 0, 180)
def logit(p): p = np.clip(p, .01, .99); return np.log(p/(1-p))

def baseline_seq(F, kelas):
    """Baseline = rata-rata bergerak TDS saat kondisi NORMAL (dibekukan saat bukan NORMAL). Sama persis dengan di ESP32."""
    b = np.empty(len(F)); cur = F[0, 0]
    for i in range(len(F)):
        if kelas[i] == 0: cur += ALPHA*(F[i, 0]-cur)
        b[i] = cur
    return b

def notifier(kelas, F, base, mf):
    """Mesin notifikasi (identik dengan ESP32). Keluaran per jendela: level 0..3, f_hat, t90_hat (menit)."""
    lv = 0; cnt = [0, 0, 0]; calm = 0; out = []
    X = fitur3(F, base); zf = mf.predict(X)
    for i in range(len(F)):
        fh = 1/(1+math.exp(-zf[i])); t90 = float(sisa_menit(fh, F[i, 8])); aktif = kelas[i] == 1 and F[i, 1] > 0.05 and F[i, 0]-base[i] > 0
        if aktif:
            for j, p in enumerate(P_LEVEL): cnt[j] = cnt[j]+1 if fh >= p else 0
            for j in (2, 1, 0):
                if cnt[j] >= PERSIST: lv = max(lv, j+1); break
        if kelas[i] == 0:
            calm += 1
            if calm >= CALM_RESET: lv = 0; cnt = [0, 0, 0]
        else: calm = 0
        out.append((lv, fh, t90))
    return out

if __name__ == "__main__":
    t0 = time.time()
    # --- bagian v2: pohon keputusan jenis kondisi (+ Random Forest pembanding) ---
    df = M.bangun_dataset({0: 450, 1: 800, 2: 160, 3: 160, 4: 260, 5: 330})
    gss = GroupShuffleSplit(1, test_size=.3, random_state=1); itr, ite = next(gss.split(df, groups=df.run)); tr = df.iloc[itr]
    dt = DecisionTreeClassifier(max_depth=6, min_samples_leaf=30, class_weight="balanced", random_state=0).fit(tr[M.FITUR].values, tr.kelas.values)

    # --- data intrusi v3 ---
    runs = [run_intrusi() for _ in range(700)]
    rows = []
    for r_id, r in enumerate(runs):
        F = M.fitur_batch(r["tds"], r["ph"], r["suhu"], r["q"]); kel = dt.predict(F); base = baseline_seq(F, kel)
        idx = np.arange(M.N_WIN-1, len(r["t"])); post = idx >= r["onset"]+2
        t90_tot = -math.log(0.1)/r["k"]; rem = (t90_tot-(r["t"][idx]-r["ton"]))/60
        for j in np.where(post)[0]: rows.append((r_id, *fitur3(F[j:j+1], base[j:j+1])[0], r["f"][idx[j]], rem[j]))
    D = pd.DataFrame(rows, columns=["run", *FIT3, "f", "rem90"])
    tr_r, te_r = next(GroupShuffleSplit(1, test_size=.3, random_state=2).split(D, groups=D.run))
    Dtr, Dte = D.iloc[tr_r], D.iloc[te_r]; Xtr, Xte = Dtr[FIT3].values, Dte[FIT3].values
    mf = LinearRegression().fit(Xtr, logit(Dtr.f.values))
    kt = Dtr.rem90 > 0.5
    rf_f = RandomForestRegressor(100, max_depth=8, min_samples_leaf=5, random_state=0, n_jobs=-1).fit(Xtr, Dtr.f.values)
    rf_t = RandomForestRegressor(100, max_depth=8, min_samples_leaf=5, random_state=0, n_jobs=-1).fit(Xtr[kt], Dtr.rem90[kt].values)

    sig = lambda z: 1/(1+np.exp(-z))
    fh = sig(mf.predict(Xte)); fr = rf_f.predict(Xte)
    kte = Dte.rem90 > 0.5; yt = Dte.rem90[kte].values
    qte = np.exp(Dte[FIT3[2]].values)
    th = sisa_menit(fh, qte)[kte.values]; tr_ = rf_t.predict(Xte[kte])
    res = {"ML1_persen_tercemar": {"MLR_MAE_poin_persen": float(np.abs(fh-Dte.f.values).mean()*100), "RF_MAE_poin_persen": float(np.abs(fr-Dte.f.values).mean()*100)},
           "ML1_sisa_menit_ke_90persen(MLR f + fisika k=Q/V)": {"MLR_MAE_menit": float(np.abs(th-yt).mean()), "RF_MAE_menit": float(np.abs(tr_-yt).mean()),
                                         "MLR_MAE_saat_sisa_le20": float(np.abs(th-yt)[yt <= 20].mean()), "RF_MAE_saat_sisa_le20": float(np.abs(tr_-yt)[yt <= 20].mean())},
           "koef_f": dict(b0=float(mf.intercept_), **dict(zip(FIT3, map(float, mf.coef_))))}

    # --- evaluasi notifikasi pada run uji (urut waktu, termasuk sebelum onset) ---
    test_runs = sorted(set(D.run.iloc[te_r])); lead = {1: [], 2: [], 3: []}; miss = {1: 0, 2: 0, 3: 0}
    for r_id in test_runs:
        r = runs[r_id]; F = M.fitur_batch(r["tds"], r["ph"], r["suhu"], r["q"]); kel = dt.predict(F); base = baseline_seq(F, kel)
        o = notifier(kel, F, base, mf); lv = np.array([x[0] for x in o]); ftr = r["f"][M.N_WIN-1:]
        for j, p in enumerate(P_LEVEL, 1):
            tt = np.argmax(ftr >= p) if (ftr >= p).any() else None; ta = np.argmax(lv >= j) if (lv >= j).any() else None
            if tt is None: continue
            if ta is None: miss[j] += 1
            else: lead[j].append(tt-ta)          # + = notifikasi lebih awal dari kejadian (menit)
    n_run = len(test_runs); nm = {1: "HATI-HATI 10%", 2: "WASPADA 50%", 3: "BAHAYA 90%"}
    res["notifikasi_intrusi"] = {nm[j]: dict(median_lead_menit=float(np.median(lead[j])), p10_lead=float(np.percentile(lead[j], 10)), p90_lead=float(np.percentile(lead[j], 90)),
                                              tidak_terdeteksi_persen=100*miss[j]/n_run) for j in (1, 2, 3)}
    # alarm palsu: kondisi lain yang BUKAN intrusi
    fa = {}
    for jenis, nama in ((0, "NORMAL"), (2, "PH_ASAM"), (3, "PH_BASA"), (4, "TDS_TINGGI_STABIL"), (5, "SENSOR_ANOMALI")):
        n_fa = 0
        for _ in range(200):
            t_, tds, ph, suhu, q, lab, trem = M.skenario(jenis); F = M.fitur_batch(tds, ph, suhu, q); kel = dt.predict(F); base = baseline_seq(F, kel)
            n_fa += max(x[0] for x in notifier(kel, F, base, mf)) >= 1
        fa[nama] = 100*n_fa/200
    res["alarm_palsu_persen_run"] = fa
    json.dump(res, open("hasil_ml3.json", "w"), indent=1)
    pickle.dump(dict(dt=dt, mf=mf, runs=runs), open("model3.pkl", "wb"))
    print(json.dumps(res, indent=1)); print("selesai %.1f s" % (time.time()-t0))
