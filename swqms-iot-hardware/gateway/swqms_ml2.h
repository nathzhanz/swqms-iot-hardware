// SWQMS ML v2 untuk ESP32 (gateway): jendela 10 sampel -> fitur -> Decision Tree (kelas) + MLR (waktu kritis).
// Pakai: SwqmsMl2 ml2;  ml2.tambah(detik, tds, ph, suhu, debitMlS);  lalu baca ml2.hasil().
// Hanya float dan <math.h>; tidak ada alokasi memori dinamis. Model ada di swqms_ml2_model.h (otomatis dari Python).
#pragma once
#include <math.h>
#include "swqms_ml2_model.h"

enum Ml2Level { ML2_LV_NONE = 0, ML2_LV_WASPADA = 1, ML2_LV_SIAGA = 2, ML2_LV_AWAS = 3 };
struct Ml2Hasil {
  bool siap;          // jendela sudah terisi 10 sampel
  int  kelas;         // 0..5 (lihat swqms_ml2_model.h)
  float tKritisMenit; // dari MLR; -1 bila tidak berlaku
  int  level;         // Ml2Level (hanya bila kelas = INTRUSI_TDS)
  int  status;        // 0 baik, 1 perlu perhatian, 2 tidak layak -> kompatibel field8 ThingSpeak
  Ml2Fitur f;
};

class SwqmsMl2 {
 public:
  void tambah(float detik, float tds, float ph, float suhu, float debit) {
    (void)detik;                       // jendela diasumsikan 60 detik/sampel (Tabel 3.6, status BAIK)
    int i = idx_ % ML2_N_WIN; tds_[i] = tds; ph_[i] = ph; suhu_[i] = suhu; q_[i] = debit; idx_++;
    if (idx_ >= ML2_N_WIN) { h_.siap = true; hitung(); } else h_.siap = false;
  }
  const Ml2Hasil &hasil() const { return h_; }
 private:
  float tds_[ML2_N_WIN], ph_[ML2_N_WIN], suhu_[ML2_N_WIN], q_[ML2_N_WIN]; long idx_ = 0; Ml2Hasil h_ = {};
  float at(const float *a, int k) const { return a[(idx_ - ML2_N_WIN + k) % ML2_N_WIN]; }   // k=0 tertua
  static void ols(const float *y, int n, float &b) {                                       // slope per menit
    float tm = (n - 1) / 2.0f, ym = 0; for (int i = 0; i < n; i++) ym += y[i]; ym /= n;
    float sxy = 0, sxx = 0; for (int i = 0; i < n; i++) { sxy += (i - tm) * (y[i] - ym); sxx += (i - tm) * (i - tm); } b = sxy / sxx;
  }
  void hitung() {
    float y[ML2_N_WIN], p[ML2_N_WIN]; for (int i = 0; i < ML2_N_WIN; i++) { y[i] = at(tds_, i); p[i] = at(ph_, i); }
    float b, b1, b2, bp; ols(y, ML2_N_WIN, b); ols(y, ML2_N_WIN / 2, b1); ols(y + ML2_N_WIN / 2, ML2_N_WIN - ML2_N_WIN / 2, b2); ols(p, ML2_N_WIN, bp);
    float ym = 0; for (int i = 0; i < ML2_N_WIN; i++) ym += y[i]; ym /= ML2_N_WIN;
    float tm = (ML2_N_WIN - 1) / 2.0f, a = ym - b * tm, ss = 0, jm = 0, qm = 0;
    for (int i = 0; i < ML2_N_WIN; i++) { float r = y[i] - (a + b * i); ss += r * r; if (i) { float d = fabsf(y[i] - y[i - 1]); if (d > jm) jm = d; } qm += at(q_, i); }
    Ml2Fitur &f = h_.f; f.tds = y[ML2_N_WIN - 1]; f.slope = b; f.curv = b2 - b1; f.rstd = sqrtf(ss / ML2_N_WIN); f.jmax = jm;
    f.ph = p[ML2_N_WIN - 1]; f.ph_slope = bp; f.suhu = at(suhu_, ML2_N_WIN - 1); f.debit = qm / ML2_N_WIN;
    h_.kelas = ml2PohonKelas(f);
    h_.tKritisMenit = -1; h_.level = ML2_LV_NONE;
    if (h_.kelas == 1 && f.tds < ML2_C_LIMIT && f.slope > 0.05f) {                       // MLR hanya berlaku pada rezim latihnya
      float gap = ML2_C_LIMIT - f.tds; if (gap < 1) gap = 1; float sl = f.slope < 0.01f ? 0.01f : f.slope;
      float lt = ML2_B0 + ML2_B_LNGAP * logf(gap) + ML2_B_LNSLOPE * logf(sl) + ML2_B_CURV * f.curv + ML2_B_DEBIT * f.debit;
      float t = expf(lt); if (t > 60) t = 60; h_.tKritisMenit = t;
      h_.level = t <= ML2_T_REACT_MIN ? ML2_LV_AWAS : (t <= ML2_T_SIAGA_MIN ? ML2_LV_SIAGA : ML2_LV_WASPADA);
    }
    switch (h_.kelas) {
      case 0: h_.status = 0; break;
      case 2: case 3: h_.status = 2; break;
      case 1: h_.status = (h_.tKritisMenit < 0 || h_.level == ML2_LV_AWAS || f.tds >= ML2_C_LIMIT) ? 2 : 1; break;
      default: h_.status = 1;
    }
  }
};
