"""
ambil_thingspeak.py  -  baca CSV hasil export ThingSpeak (kanal data) dan "putar ulang" skrip MATLAB
SWQMS ML v3 di atas data asli, supaya kelihatan apa yang akan dikatakan model pada kejadian nyata.

Cara pakai (di terminal VS Code, di folder proyek):
    py ambil_thingspeak.py feeds.csv
Hasil: tabel di terminal + file hasil/data_asli.png + hasil/replay_menit.csv
"""
import sys, os
import numpy as np
import pandas as pd

WIB = pd.Timedelta(hours=7)
N, V, ALPHA, PERSIST, CALM_RESET = 10, 20.0, 0.1, 2, 5
P = [0.1, 0.5, 0.9]
B0 = -15.8972352
B = np.array([4.0168353, -1.9290739, 2.3484651, -0.0112754, -0.2853186,
              -0.1058595, 0.1415762, -0.3292795, 0.0856896, 0.1295938])
NAMA = ["NORMAL", "INTRUSI TDS", "PH ASAM", "PH BASA", "TDS TINGGI STABIL", "SENSOR ANOMALI"]


# ---------------------------------------------------------------- 1. baca + bersihkan
def baca_feeds(path):
    df = pd.read_csv(path, skipinitialspace=True)
    df = df.rename(columns={"field1": "tds", "field2": "ph", "field3": "suhu", "field4": "debit",
                            "field5": "rssi", "field6": "snr", "field7": "hilang", "field8": "status_alat"})
    df = df.drop(columns=[c for c in ["status"] if c in df.columns])
    df["t"] = pd.to_datetime(df["created_at"], utc=True).dt.tz_localize(None)       # UTC
    for c in ["tds", "ph", "suhu", "debit", "rssi", "snr", "hilang", "status_alat"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["wib"] = df["t"] + WIB
    # paket / pembacaan rusak: TDS 0 (ADC gagal) atau sinyal sangat lemah
    df["rusak"] = (df["tds"] <= 5) | (df["snr"] < 5) | df[["tds", "ph", "suhu", "debit"]].isna().any(axis=1)
    return df[["entry_id", "t", "wib", "tds", "ph", "suhu", "debit", "rssi", "snr", "hilang", "status_alat", "rusak"]]


# ---------------------------------------------------------------- 2. pohon keputusan (sama dg skrip .m)
def pohon(tds, ph, slope, rstd, jmax, tambalan=True):
    if ph <= 8.48542:
        if ph <= 6.52107:
            return 2
        if slope <= 1.70725:
            if tds <= 325.35471:
                if rstd <= 13.66127:
                    if tambalan:
                        return 0
                    return 5 if rstd <= 0.11299 else 0
                return 5
            if rstd <= 0.20239:
                return 4 if tambalan else 5
            return 4 if jmax <= 61.69864 else 5
        if jmax <= 109.33228:
            if tds <= 201.22639:
                return 1 if jmax <= 57.84704 else 5
            return 1
        return 5 if slope <= 51.20144 else 1
    return 3


# ---------------------------------------------------------------- 3. putar ulang (mirror skrip .m)
def putar_ulang(df, tambalan=True, ph_offset=0.6, buang_rusak=False):
    d = df[~df.rusak] if buang_rusak else df
    d = d[~d[["tds", "ph", "suhu", "debit"]].isna().any(axis=1)]
    t_all = d["t"].values.astype("datetime64[s]").astype(np.int64) / 60.0           # menit
    st = dict(lv=0, base=np.nan, pack=0, kel=np.nan, tlast=np.nan)
    g = np.arange(-(N - 1), 1)
    hasil, pesan = [], []
    for i in range(len(d)):
        now = t_all[i]
        m = (t_all <= now) & (t_all >= now - 12)
        if m.sum() < 6:
            continue
        tm = t_all[m] - now
        tm, iu = np.unique(tm, return_index=True)
        X = d[["tds", "ph", "suhu", "debit"]].values[m][iu]
        tRel = round(now * 10) / 10
        if not np.isnan(st["tlast"]) and (tRel - st["tlast"]) < 0.75:
            continue
        if tm[0] > g[0] + 0.5:
            continue
        y, yp, ys, yq = (np.interp(g, tm, X[:, k]) for k in range(4))
        x = np.arange(N); H = N // 2
        p1 = np.polyfit(x, y, 1); slope = p1[0]
        curv = np.polyfit(x[H:], y[H:], 1)[0] - np.polyfit(x[:H], y[:H], 1)[0]
        rstd = np.sqrt(np.mean((y - (p1[1] + p1[0] * x)) ** 2)); jmax = np.abs(np.diff(y)).max()
        tds, ph, suhu, debit = y[-1], yp[-1] + ph_offset, ys[-1], yq.mean()
        kel = pohon(tds, ph, slope, rstd, jmax, tambalan)
        base = st["base"]
        if np.isnan(base): base = tds
        if kel == 0: base += ALPHA * (tds - base)
        a, b, c = np.log(max(tds - base, 1)), np.log(max(slope, .01)), np.log(max(debit, 1))
        xf = np.array([a, b, c, curv, a*a, b*b, a*b, c*c, a*c, b*c])
        fh = 1 / (1 + np.exp(-(B0 + B @ xf)))
        aktif = kel == 1 and slope > 0.05 and (tds - base) > 0
        BS = PERSIST + 1; calm = st["pack"] // BS**3; r = st["pack"] - calm * BS**3
        cnt = [r % BS, (r // BS) % BS, r // BS**2]; lv = st["lv"]
        if aktif:
            for j in range(3): cnt[j] = min(cnt[j] + 1, PERSIST) if fh >= P[j] else 0
            for j in (2, 1, 0):
                if cnt[j] >= PERSIST: lv = max(lv, j + 1); break
        if kel == 0:
            calm = min(calm + 1, CALM_RESET)
            if calm >= CALM_RESET: lv = 0; cnt = [0, 0, 0]
        else: calm = 0
        jam = d["wib"].iloc[i].strftime("%H:%M:%S")
        if lv > st["lv"]:
            pesan.append((jam, ["", "HATI-HATI", "WASPADA", "BAHAYA"][lv] + f" (persen {fh*100:.0f}%)"))
        elif lv == 0 and st["lv"] > 0:
            pesan.append((jam, "NORMAL (reset)"))
        elif np.isnan(st["kel"]) or kel != st["kel"]:
            pesan.append((jam, f"Kondisi air: {NAMA[kel]}  (TDS {tds:.0f}, pH {ph:.2f}, debit {debit:.0f})"))
        hasil.append(dict(wib=jam, tds=tds, slope=slope, rstd=rstd, jmax=jmax, debit=debit,
                          kelas=kel, persen=fh * 100 if aktif else np.nan, level=lv))
        st = dict(lv=lv, base=base, pack=cnt[0] + BS*cnt[1] + BS**2*cnt[2] + BS**3*calm, kel=kel, tlast=tRel)
    return pd.DataFrame(hasil), pesan


# ---------------------------------------------------------------- 4. ringkas + gambar
def ringkas_data(df):
    print(f"Baris data: {len(df)} | {df.wib.iloc[0]:%H:%M:%S} sampai {df.wib.iloc[-1]:%H:%M:%S} WIB")
    print(f"Pembacaan rusak (TDS 0 / sinyal lemah): {int(df.rusak.sum())} baris -> entry {list(df[df.rusak].entry_id)}")
    gap = df.t.diff().dt.total_seconds().div(60)
    besar = df[gap > 3]
    for _, r in besar.iterrows():
        print(f"Data bolong {gap[r.name]:.1f} menit sebelum {r.wib:%H:%M:%S} WIB (entry {int(r.entry_id)})")
    print(f"Debit: {(df.debit == 0).mean()*100:.0f}% pembacaan bernilai 0, sisanya lonjakan sesaat (maks {df.debit.max():.0f} mL/s)")


def gambar(df, rep, path):
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(4, 1, figsize=(11, 9), sharex=True)
    ok = df[~df.rusak]
    ax[0].plot(ok.wib, ok.tds, color="#1f5fa8", lw=1.4); ax[0].set_ylabel("TDS (ppm)")
    ax[1].plot(df.wib, df.debit, color="#2a8c5a", lw=0.8, marker=".", ms=3); ax[1].set_ylabel("Debit (mL/s)")
    ax[2].plot(df.wib, df.ph, color="#a0522d", lw=1.2); ax[2].set_ylabel("pH (belum kalibrasi)")
    if len(rep):
        w = pd.to_datetime(df.wib.iloc[0].strftime("%Y-%m-%d ") + rep.wib)
        ax[3].step(w, rep.kelas, where="post", color="#444", lw=1.4); ax[3].set_yticks(range(6))
        ax[3].set_yticklabels([f"{i} {NAMA[i]}" for i in range(6)], fontsize=7)
        ax[3].set_ylabel("Kelas model")
    ax[3].set_xlabel("Jam (WIB)")
    for a in ax: a.grid(alpha=.25)
    fig.tight_layout(); fig.savefig(path, dpi=130)


if __name__ == "__main__":
    f = sys.argv[1] if len(sys.argv) > 1 else "feeds.csv"
    os.makedirs("hasil", exist_ok=True)
    df = baca_feeds(f)
    ringkas_data(df)
    rep, pesan = putar_ulang(df, tambalan=True, ph_offset=0.6)
    rep.to_csv("hasil/replay_menit.csv", index=False)
    print("\nPesan Discord yang dikirim skrip (versi sekarang):")
    for jam, p in pesan: print(f"  {jam}  {p}")
    gambar(df, rep, "hasil/data_asli.png")
    print("\nGrafik: hasil/data_asli.png")
