"""Ekspor model v3 -> swqms_ml3_model.h  (pohon kondisi + koefisien MLR + parameter notifikasi)"""
import pickle, numpy as np
import swqms_ml2 as M, swqms_ml3 as T
d = pickle.load(open("model3.pkl", "rb")); dt, mf = d["dt"], d["mf"]; Tr = dt.tree_
def emit(n, ind):
    p = "  "*ind
    if Tr.children_left[n] == -1: return f"{p}return {int(dt.classes_[np.argmax(Tr.value[n][0])])};\n"
    f = M.FITUR[Tr.feature[n]]; th = Tr.threshold[n]
    return f"{p}if (f.{f} <= {th:.5f}f) {{\n" + emit(Tr.children_left[n], ind+1) + f"{p}}} else {{\n" + emit(Tr.children_right[n], ind+1) + f"{p}}}\n"
coef = ", ".join(f"{c:.7f}f" for c in mf.coef_)
h = f"""// ===== DIBUAT OTOMATIS oleh export3.py dari model terlatih -- jangan edit manual =====
#pragma once
#define ML3_N_WIN     {M.N_WIN}
#define ML3_V_LITER   {M.V_TANK_L}f
#define ML3_ALPHA     {T.ALPHA}f
#define ML3_PERSIST   {T.PERSIST}
#define ML3_CALM_RESET {T.CALM_RESET}
#define ML3_P1 {T.P_LEVEL[0]}f   // HATI-HATI
#define ML3_P2 {T.P_LEVEL[1]}f   // WASPADA
#define ML3_P3 {T.P_LEVEL[2]}f   // BAHAYA
// ML1: logit(f) = B0 + sum(B[i]*x[i]); x = [a, b, c, curv, a*a, b*b, a*b, c*c, a*c, b*c]
//      a=ln(TDS-baseline), b=ln(slope ppm/menit), c=ln(debit mL/s)
#define ML3_B0 {mf.intercept_:.7f}f
static const float ML3_B[10] = {{ {coef} }};
struct Ml3Fitur {{ float tds, slope, curv, rstd, jmax, ph, ph_slope, suhu, debit; }};
// ML2: decision tree (kedalaman {dt.get_depth()}, {dt.get_n_leaves()} daun). Kelas: 0 NORMAL,1 INTRUSI_TDS,2 PH_ASAM,3 PH_BASA,4 TDS_TINGGI_STABIL,5 SENSOR_ANOMALI
static inline int ml3PohonKelas(const Ml3Fitur &f) {{
""" + emit(0, 1) + "}\n"
open("swqms_ml3_model.h", "w").write(h); print("ok", len(h))
