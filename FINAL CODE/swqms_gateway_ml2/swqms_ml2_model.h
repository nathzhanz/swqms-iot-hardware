// ===== DIBUAT OTOMATIS oleh export_c.py dari model terlatih -- jangan edit manual =====
#pragma once
#define ML2_C_LIMIT      500.0f
#define ML2_PH_MIN       6.5f
#define ML2_PH_MAX       8.5f
#define ML2_N_WIN        10
#define ML2_T_REACT_MIN  5.0f
#define ML2_T_SIAGA_MIN  15.0f
// ML1: ln(t_kritis_menit) = b0 + b1*ln(gap) + b2*ln(slope) + b3*curv + b4*debit   (gap = C_LIMIT - TDS)
#define ML2_B0 -0.5897481f
#define ML2_B_LNGAP 0.8894084f
#define ML2_B_LNSLOPE -0.4445331f
#define ML2_B_CURV -0.0223243f
#define ML2_B_DEBIT -0.0112501f
struct Ml2Fitur { float tds, slope, curv, rstd, jmax, ph, ph_slope, suhu, debit; };
// ML2: decision tree (kedalaman 6, 22 daun). Kelas: 0 NORMAL,1 INTRUSI_TDS,2 PH_ASAM,3 PH_BASA,4 TDS_TINGGI_STABIL,5 SENSOR_ANOMALI
static inline int ml2PohonKelas(const Ml2Fitur &f) {
  if (f.ph <= 8.48542f) {
    if (f.ph <= 6.52107f) {
      if (f.ph <= 6.48729f) {
        if (f.ph <= 6.44840f) {
          return 2;
        } else {
          return 2;
        }
      } else {
        return 2;
      }
    } else {
      if (f.slope <= 1.70725f) {
        if (f.tds <= 325.35471f) {
          if (f.rstd <= 13.66127f) {
            if (f.rstd <= 0.11299f) {
              return 5;
            } else {
              return 0;
            }
          } else {
            if (f.suhu <= 24.91732f) {
              return 5;
            } else {
              return 5;
            }
          }
        } else {
          if (f.rstd <= 0.20239f) {
            return 5;
          } else {
            if (f.jmax <= 61.69864f) {
              return 4;
            } else {
              return 5;
            }
          }
        }
      } else {
        if (f.jmax <= 109.33228f) {
          if (f.tds <= 201.22639f) {
            if (f.jmax <= 57.84704f) {
              return 1;
            } else {
              return 5;
            }
          } else {
            if (f.tds <= 313.49480f) {
              return 1;
            } else {
              return 1;
            }
          }
        } else {
          if (f.slope <= 51.20144f) {
            if (f.tds <= 420.94722f) {
              return 5;
            } else {
              return 5;
            }
          } else {
            if (f.rstd <= 67.52420f) {
              return 1;
            } else {
              return 1;
            }
          }
        }
      }
    }
  } else {
    if (f.ph <= 8.51881f) {
      return 3;
    } else {
      if (f.ph <= 8.55175f) {
        return 3;
      } else {
        if (f.ph <= 8.58422f) {
          return 3;
        } else {
          return 3;
        }
      }
    }
  }
}
