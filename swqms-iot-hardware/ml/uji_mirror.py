"""Uji logika skrip .m: tiruan Python langkah-demi-langkah (termasuk state lewat kanal: bulat 6 digit %g)
dibandingkan dengan implementasi acuan (uji_silang3.csv)."""
import re, numpy as np, pandas as pd
s = open("thingspeak/swqms_analisis_ml3.m").read()
num = lambda n: float(re.search(rf"{n} = ([\d.\-]+);", s).group(1))
B0 = num("B0"); B = np.array(re.search(r"B  = \[(.*?)\];", s).group(1).split(), float)
N, V, ALPHA, PERSIST, CALM = 10, 20, .1, 2, 5; P = [.1, .5, .9]
tree = re.search(r"jenis kondisi ---\n(.*?)\n    % --- 5c", s, re.S).group(1)
def kelas_dari(env):  # evaluasi pohon dari teks .m
    py = []; ind = 0
    for ln in tree.splitlines():
        t = ln.strip()
        if not t: continue
        if t.startswith("if "): py.append("  "*ind + "if " + t[3:] + ":"); ind += 1
        elif t == "else": ind -= 1; py.append("  "*ind + "else:"); ind += 1
        elif t == "end": ind -= 1
        else: py.append("  "*ind + t.rstrip(";").replace("kelas =", "K =")); 
    loc = dict(env); exec("\n".join(py), {}, loc); return loc["K"]
g6 = lambda x: float("%g" % x)
def slope(v): x = np.arange(len(v)); return np.polyfit(x, v, 1)
df = pd.read_csv("uji_silang3.csv"); bad = dict(k=0, l=0, p=0, s=0); n = 0; mp = ms = 0
for rid, G in df.groupby("run"):
    st = dict(lv=0, base=np.nan, pack=0)
    for i in range(N-1, len(G)):
        W = G.iloc[i-N+1:i+1]; y, yp, ysu, yq = W.tds.values, W.ph.values, W.suhu.values, W.q.values
        x = np.arange(N); p1 = np.polyfit(x, y, 1); H = N//2
        env = dict(tds=y[-1], slope=p1[0], curv=np.polyfit(x[H:], y[H:], 1)[0]-np.polyfit(x[:H], y[:H], 1)[0],
                   rstd=np.sqrt(np.mean((y-(p1[1]+p1[0]*x))**2)), jmax=np.abs(np.diff(y)).max(), ph=yp[-1],
                   ph_slope=np.polyfit(x, yp, 1)[0], suhu=ysu[-1], debit=yq.mean())
        kel = kelas_dari(env); base = st["base"]
        if np.isnan(base): base = env["tds"]
        if kel == 0: base += ALPHA*(env["tds"]-base)
        a, b, c = np.log(max(env["tds"]-base, 1)), np.log(max(env["slope"], .01)), np.log(max(env["debit"], 1))
        xf = np.array([a, b, c, env["curv"], a*a, b*b, a*b, c*c, a*c, b*c]); fh = 1/(1+np.exp(-(B0+B@xf)))
        aktif = kel == 1 and env["slope"] > .05 and env["tds"]-base > 0
        BS = PERSIST+1; calm = st["pack"]//BS**3; r = st["pack"]-calm*BS**3; cnt = [r % BS, (r//BS) % BS, r//BS**2]; lv = st["lv"]
        if aktif:
            for j in range(3): cnt[j] = min(cnt[j]+1, PERSIST) if fh >= P[j] else 0
            for j in (2, 1, 0):
                if cnt[j] >= PERSIST: lv = max(lv, j+1); break
        if kel == 0:
            calm = min(calm+1, CALM)
            if calm >= CALM: lv = 0; cnt = [0, 0, 0]
        else: calm = 0
        k = max(env["debit"], 1)/1000/V; om = max(1-fh, 1e-3)
        pers = fh*100 if aktif else 0; sis = min(max(np.log(om/.1)/k/60, 0), 180) if aktif else -1
        st = dict(lv=lv, base=g6(base), pack=cnt[0]+BS*cnt[1]+BS**2*cnt[2]+BS**3*calm)   # round-trip via kanal
        ref = G.iloc[i]; n += 1
        bad["k"] += kel != ref.kelas_py; bad["l"] += lv != ref.level_py
        dp = abs(pers-ref.persen_py); ds = abs(sis-ref.sisa_py); mp = max(mp, dp); ms = max(ms, ds); bad["p"] += dp > .5; bad["s"] += ds > .5
print(f"jendela={n} beda kelas={bad['k']} beda level={bad['l']} persen>0,5={bad['p']} (maks {mp:.3f}) sisa>0,5mnt={bad['s']} (maks {ms:.3f})")
