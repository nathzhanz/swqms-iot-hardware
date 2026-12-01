"""Grafik contoh 1 kejadian air masuk: TDS, persen tercemar, dan kapan 3 notifikasi bunyi."""
import pickle, numpy as np, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
import swqms_ml2 as M, swqms_ml3 as T
d = pickle.load(open("model3.pkl", "rb")); dt, mf = d["dt"], d["mf"]
M.rng = np.random.default_rng(7); T.rng = M.rng; r = T.run_intrusi()
F = M.fitur_batch(r["tds"], r["ph"], r["suhu"], r["q"]); kel = dt.predict(F); base = T.baseline_seq(F, kel); out = T.notifier(kel, F, base, mf)
tm = r["t"][M.N_WIN-1:]/60; lv = np.array([o[0] for o in out]); fh = np.array([o[1] for o in out])*100; f = r["f"][M.N_WIN-1:]*100
BL, OR, GR = "#2a6fdb", "#e07b00", "#6b7280"; cols = {1: "#d4a800", 2: "#e07b00", 3: "#c62828"}; nm = {1: "HATI-HATI", 2: "WASPADA", 3: "BAHAYA"}
fig, ax = plt.subplots(2, 1, figsize=(9, 6.2), sharex=True)
ax[0].plot(r["t"]/60, r["tds"], color=BL, lw=1.6, label="TDS terukur"); ax[0].plot(tm, base, color=GR, lw=1.4, ls="--", label="baseline (TDS normal)")
ax[0].axvline(r["ton"]/60, color=GR, lw=1, ls=":"); ax[0].text(r["ton"]/60+.5, ax[0].get_ylim()[1]*.97, "air masuk", color=GR, va="top", fontsize=9)
ax[0].set_ylabel("TDS (ppm)"); ax[0].legend(frameon=False, loc="center right")
ax[1].plot(tm, f, color=BL, lw=1.6, label="persen tercemar (sebenarnya)"); ax[1].plot(tm, fh, color=OR, lw=1.4, ls="--", label="perkiraan model (MLR)")
for j, p in enumerate((10, 50, 90), 1):
    ax[1].axhline(p, color=cols[j], lw=.8, ls=":")
    if (lv >= j).any(): t_ = tm[np.argmax(lv >= j)]; ax[1].plot(t_, p, "o", ms=9, color=cols[j], mec="white", mew=2); ax[1].annotate(f"{nm[j]} {p}%", (t_, p), xytext=(6, -14), textcoords="offset points", fontsize=9)
ax[1].set_ylabel("air tercemar (%)"); ax[1].set_xlabel("waktu (menit)"); ax[1].set_ylim(-3, 103); ax[1].legend(frameon=False, loc="lower right")
for a in ax: a.spines[["top", "right"]].set_visible(False); a.grid(alpha=.15)
fig.suptitle("Contoh 1 kejadian (data simulasi): 3 notifikasi muncul saat air tercemar 10% / 50% / 90%", fontsize=11); fig.tight_layout(); fig.savefig("fig_ml3_contoh.png", dpi=150)
print("ok", [float(tm[np.argmax(lv >= j)]) if (lv >= j).any() else None for j in (1, 2, 3)])
