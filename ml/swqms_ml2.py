"""
SWQMS ML v2  --  ML1: Multilinear Regression (estimasi waktu kritis)
                 ML2: Decision Tree (klasifikasi jenis kondisi air)
                 Pembanding: Random Forest (regresi & klasifikasi)
Data = SIMULASI (fisika CSTR) sampai data sensor asli terkumpul. Ganti bagian 'DATA' dengan CSV hardware nanti.
Jalankan:  python swqms_ml2.py      (butuh numpy, pandas, scikit-learn, matplotlib)
"""
import json, time, math
import numpy as np, pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.tree import DecisionTreeClassifier, export_text
from sklearn.ensemble import RandomForestRegressor, RandomForestClassifier
from sklearn.model_selection import GroupShuffleSplit
from sklearn.metrics import (mean_absolute_error, r2_score, accuracy_score, f1_score,
                             confusion_matrix, classification_report)

# ============ 1. PARAMETER & THRESHOLD (semua angka penting ada di sini) ============
C_LIMIT   = 500.0    # ppm  batas kritis TDS      [regulasi: EPA secondary 500; Permenkes 2/2023 baik < 300]
PH_MIN, PH_MAX = 6.5, 8.5  # rentang pH layak     [regulasi: Permenkes 2/2023]
V_TANK_L  = 20.0     # liter volume tandon mock-up [desain]
N_WIN     = 10       # sampel per jendela fitur (10 menit @ 60 detik) [desain]
DT_S      = 60.0     # detik antar sampel          [Tabel 3.6 status BAIK]
T_REACT_MIN = 5.0    # menit minimum untuk bereaksi [kebijakan]  -> AWAS bila t_kritis <= ini
T_SIAGA_MIN = 15.0   # menit                         [kebijakan]  -> SIAGA bila <= ini
KELAS = ["NORMAL", "INTRUSI_TDS", "PH_ASAM", "PH_BASA", "TDS_TINGGI_STABIL", "SENSOR_ANOMALI"]
FITUR = ["tds", "slope", "curv", "rstd", "jmax", "ph", "ph_slope", "suhu", "debit"]
rng = np.random.default_rng(7)

# ============ 2. DATA: simulator skenario ============
def ols(t, y):
    tm, ym = t.mean(), y.mean(); b = ((t-tm)*(y-ym)).sum()/((t-tm)**2).sum(); return b, ym-b*tm

def fitur_jendela(tds, ph, suhu, q):
    """Fitur dari N_WIN sampel terakhir. HARUS identik dengan versi C++ (swqms_ml2.h)."""
    t = np.arange(N_WIN)*DT_S/60.0                      # menit
    b, a = ols(t, tds); res = tds-(a+b*t)
    h = N_WIN//2
    b1,_ = ols(t[:h], tds[:h]); b2,_ = ols(t[h:], tds[h:])
    bp,_ = ols(t, ph)
    return [tds[-1], b, b2-b1, math.sqrt((res**2).mean()), np.abs(np.diff(tds)).max(), ph[-1], bp, suhu[-1], q.mean()]

_T = np.arange(N_WIN)*DT_S/60.0
def _slopes(Y, t):                       # slope OLS tiap baris Y terhadap t (vektor)
    tc = t-t.mean(); return (Y-Y.mean(1, keepdims=True))@tc/(tc**2).sum()
def fitur_batch(tds, ph, suhu, q):
    """Versi cepat fitur_jendela untuk SEMUA jendela satu run sekaligus (hasil sama persis)."""
    from numpy.lib.stride_tricks import sliding_window_view as sw
    Y, P, Q = sw(tds, N_WIN), sw(ph, N_WIN), sw(q, N_WIN); h = N_WIN//2
    b = _slopes(Y, _T); a = Y.mean(1)-b*_T.mean(); res = Y-(a[:, None]+b[:, None]*_T)
    b1 = _slopes(Y[:, :h], _T[:h]); b2 = _slopes(Y[:, h:], _T[h:])
    return np.column_stack([Y[:, -1], b, b2-b1, np.sqrt((res**2).mean(1)), np.abs(np.diff(Y, axis=1)).max(1),
                            P[:, -1], _slopes(P, _T), suhu[N_WIN-1:], Q.mean(1)])

def skenario(jenis):
    """Satu run ~ 70 menit. Mengembalikan deret & label per sampel (kelas) + sisa waktu kritis sebenarnya."""
    n = 70; t = np.arange(n)*DT_S
    c0 = rng.uniform(90, 300); sig = rng.uniform(1, 8); q = np.clip(rng.normal(rng.uniform(8, 40), 0.6, n), 1, None)
    suhu = rng.uniform(25, 31)+rng.normal(0, .15, n).cumsum()*0.1
    tds = np.full(n, c0)+rng.normal(0, sig, n); ph0 = rng.uniform(6.6, 8.4); ph_true = np.full(n, ph0); ph = ph_true+rng.normal(0, .04, n)
    lab = np.zeros(n, int); trem = np.full(n, np.nan)
    onset = int(rng.integers(18, 34)); k = q.mean()/1000/V_TANK_L           # 1/detik
    if jenis == 1:                                                        # intrusi TDS (CSTR)
        cin = rng.uniform(550, 1500); ton = t[onset]
        c = np.where(t < ton, c0, cin+(c0-cin)*np.exp(-k*(t-ton))); tds = c+rng.normal(0, sig, n)
        tstar = ton - math.log((C_LIMIT-cin)/(c0-cin))/k
        lab[onset+2:] = 1; trem = (tstar - t)/60.0
        lab[onset:onset+2] = -1                                           # zona transisi: dibuang
    elif jenis in (2, 3):                                                 # pH turun / naik
        tgt = rng.uniform(5.0, 6.2) if jenis == 2 else rng.uniform(8.8, 10.0); ton = t[onset]
        ph_true = np.where(t < ton, ph0, tgt+(ph0-tgt)*np.exp(-k*3*(t-ton))); ph = ph_true+rng.normal(0, .04, n)
        keluar = (ph_true < PH_MIN) if jenis == 2 else (ph_true > PH_MAX)          # kelas = keadaan fisik sesungguhnya vs rentang regulasi
        lab[:] = np.where(keluar, jenis, 0)
    elif jenis == 4:                                                      # air payau/sadah stabil
        base = rng.uniform(320, 900); tds = base+rng.normal(0, sig, n)+rng.uniform(-0.3, 0.3)*np.arange(n)/10; lab[:] = 4
    elif jenis == 5:                                                      # sensor bermasalah
        mode = rng.integers(0, 3); lab[:] = 5   # (mode 1 dilabel ulang per jendela)
        if mode == 0: tds = np.full(n, rng.uniform(30, 900))                 # macet
        elif mode == 1:                                                    # lonjakan acak sesaat
            tds = c0+rng.normal(0, sig, n); idx = rng.choice(n, 6, replace=False); tds[idx] += rng.choice([-1, 1], 6)*rng.uniform(200, 900, 6)
            lab[:] = 0
            for j in idx: lab[j:j+N_WIN] = 5                                # jendela yang memuat lonjakan sesaat = anomali
        else: tds = c0+rng.normal(0, rng.uniform(40, 120), n)               # sangat berisik
    elif jenis == 0 and rng.random() < .5:                                # normal dgn drift pelan
        tds = tds + rng.uniform(-8, 8)/60.0*np.arange(n)
    tds = np.clip(tds, 0, 2000)
    return t, tds, ph, suhu, q, lab, trem

def bangun_dataset(n_run):
    parts = []; rid = 0
    for jenis, jml in n_run.items():
        for _ in range(jml):
            t, tds, ph, suhu, q, lab, trem = skenario(jenis); rid += 1
            F = fitur_batch(tds, ph, suhu, q); L = lab[N_WIN-1:]; R = trem[N_WIN-1:]; ok = L != -1
            n = ok.sum(); trm = R[ok] if jenis == 1 else np.full(n, np.nan)
            parts.append(np.column_stack([np.full(n, rid), np.full(n, jenis), L[ok], trm, F[ok]]))
    return pd.DataFrame(np.vstack(parts), columns=["run", "skenario", "kelas", "t_sisa_menit", *FITUR]).astype({"run": int, "skenario": int, "kelas": int})

# ============ 3. ML1: MULTILINEAR REGRESSION ============
def fitur_mlr(df):
    """Fitur linear-dalam-koefisien. ln(t) ~ ln(gap) - ln(slope) adalah hubungan fisika CSTR fase awal."""
    gap = np.clip(C_LIMIT-df["tds"].values, 1, None); sl = np.clip(df["slope"].values, 0.01, None)
    return np.column_stack([np.log(gap), np.log(sl), df["curv"].values, df["debit"].values])
FITUR_MLR = ["ln(gap=500-TDS)", "ln(slope)", "curv", "debit"]

def mlr_mentah(df): return df[["tds", "slope", "curv", "debit"]].values

def ukur_reg(y, p): 
    m = y <= 15; return dict(MAE=mean_absolute_error(y, p), MAE_urgen_le15=mean_absolute_error(y[m], p[m]),
                              R2=r2_score(y, p), P90_galat=float(np.percentile(np.abs(y-p), 90)))

if __name__ == "__main__":
    t0 = time.time()
    df = bangun_dataset({0: 450, 1: 800, 2: 160, 3: 160, 4: 260, 5: 330})
    df.to_csv("dataset_simulasi.csv", index=False); print("dataset:", df.shape, df.kelas.value_counts().sort_index().to_dict())
    out = {"parameter": dict(C_LIMIT=C_LIMIT, PH=[PH_MIN, PH_MAX], V_L=V_TANK_L, N_WIN=N_WIN, DT_S=DT_S, T_REACT_MIN=T_REACT_MIN, T_SIAGA_MIN=T_SIAGA_MIN)}

    # split per RUN agar tidak bocor (jendela dari run yang sama tidak boleh ada di train & test)
    gss = GroupShuffleSplit(1, test_size=.3, random_state=1); itr, ite = next(gss.split(df, groups=df.run))
    tr, te = df.iloc[itr], df.iloc[ite]

    # ---------- ML1 ----------
    reg = df[(df.skenario == 1) & (df.kelas == 1) & (df.tds < C_LIMIT) & (df.slope > 0.05) & (df.t_sisa_menit > 0.5) & (df.t_sisa_menit <= 60)]
    rtr, rte = reg[reg.run.isin(tr.run)], reg[reg.run.isin(te.run)]
    ytr, yte = rtr.t_sisa_menit.values, rte.t_sisa_menit.values
    m_raw = LinearRegression().fit(mlr_mentah(rtr), ytr)
    m_log = LinearRegression().fit(fitur_mlr(rtr), np.log(ytr))
    rf_r = RandomForestRegressor(n_estimators=100, max_depth=8, min_samples_leaf=5, random_state=0, n_jobs=-1).fit(rtr[FITUR].values, ytr)
    base = np.clip((C_LIMIT-rte.tds.values)/np.clip(rte.slope.values, 0.01, None), 0, 60)    # ekstrapolasi linear (gap/slope)
    pred = {"Ekstrapolasi linear (gap/slope)": base,
            "MLR mentah (target menit)": np.clip(m_raw.predict(mlr_mentah(rte)), 0, 60),
            "MLR log (DIPAKAI di ESP32)": np.clip(np.exp(m_log.predict(fitur_mlr(rte))), 0, 60),
            "Random Forest (pembanding)": rf_r.predict(rte[FITUR].values)}
    out["ML1"] = {"n_train": len(rtr), "n_test": len(rte), "hasil": {k: ukur_reg(yte, v) for k, v in pred.items()},
                  "koef_mlr_log": dict(intercept=float(m_log.intercept_), **{n: float(c) for n, c in zip(FITUR_MLR, m_log.coef_)})}
    pk = np.exp(m_log.predict(fitur_mlr(rte)))
    def lvl(x): return np.where(x <= T_REACT_MIN, 2, np.where(x <= T_SIAGA_MIN, 1, 0))
    out["ML1"]["akurasi_level_AWAS_SIAGA_WASPADA"] = {k: float((lvl(v) == lvl(yte)).mean()) for k, v in pred.items()}

    # ---------- ML2 ----------
    Xtr, ytr2, Xte, yte2 = tr[FITUR].values, tr.kelas.values, te[FITUR].values, te.kelas.values
    dt = DecisionTreeClassifier(max_depth=6, min_samples_leaf=30, class_weight="balanced", random_state=0).fit(Xtr, ytr2)
    rf = RandomForestClassifier(n_estimators=100, max_depth=8, min_samples_leaf=5, class_weight="balanced", random_state=0, n_jobs=-1).fit(Xtr, ytr2)
    res = {}
    for nm, mdl in (("Decision Tree (DIPAKAI di ESP32)", dt), ("Random Forest (pembanding)", rf)):
        t1 = time.perf_counter(); p = mdl.predict(Xte); dtm = (time.perf_counter()-t1)/len(Xte)*1e6
        res[nm] = dict(akurasi=accuracy_score(yte2, p), F1_macro=f1_score(yte2, p, average="macro"), us_per_prediksi_PC=dtm)
    out["ML2"] = {"n_train": len(tr), "n_test": len(te), "hasil": res,
                  "cm_dt": confusion_matrix(yte2, dt.predict(Xte)).tolist(), "cm_rf": confusion_matrix(yte2, rf.predict(Xte)).tolist(),
                  "per_kelas_dt": classification_report(yte2, dt.predict(Xte), target_names=KELAS, output_dict=True, zero_division=0),
                  "daun_dt": int(dt.get_n_leaves()), "simpul_rf_total": int(sum(e.tree_.node_count for e in rf.estimators_)),
                  "pentingnya_dt": dict(zip(FITUR, map(float, dt.feature_importances_))), "pentingnya_rf": dict(zip(FITUR, map(float, rf.feature_importances_)))}
    open("pohon_aturan.txt", "w").write(export_text(dt, feature_names=FITUR))
    json.dump(out, open("hasil_ml2.json", "w"), indent=1, default=float)
    import pickle; pickle.dump(dict(m_log=m_log, dt=dt, rf=rf, rf_r=rf_r, te=te, rte=rte, pk=pk), open("model.pkl", "wb"))
    print(json.dumps({k: out[k] for k in ("ML1",)}, indent=1, default=float)[:2500])
    print(json.dumps(out["ML2"]["hasil"], indent=1)); print("selesai %.1f s" % (time.time()-t0))
