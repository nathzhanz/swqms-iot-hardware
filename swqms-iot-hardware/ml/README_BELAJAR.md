# SWQMS ML v3 — panduan belajar (bahasa santai)

> **Jujur dulu:** semua angka akurasi di sini dari **data simulasi** (tangki 20 L + rumus fisika). Belum dari alat asli. Setelah alat nyala, data asli dipakai buat training ulang (lihat bagian 7).

## 1. Gambaran besar (alurmu sendiri)

```
ESP32 sender -LoRa-> ESP32 gateway -WiFi-> ThingSpeak KANAL DATA (3509969)
                                                |
                       (tiap 1 menit, TimeControl)
                                                v
                       MATLAB Analysis  = swqms_analisis_ml3.m   <- ML jalan di sini
                          |                         |
                          v                         v
              KANAL ANALISIS (3588909)      Webhook Discord (bot notif)
              (persen tercemar, sisa menit,
               level 0-3, kelas, baseline)
```
- **ESP32 tidak perlu diubah.** Dia cuma kirim TDS, pH, suhu, debit.
- **Web server Vercel tidak perlu.** ThingSpeak sudah jadi server + dashboard. Vercel baru kepake kalau nanti mau tampilan web custom.
- **Dashboard kamu = ThingSpeak** (grafik kanal data + kanal analisis) **+ Discord** (notif). Cukup.

## 2. Apa yang diprediksi?

Persen = **berapa % isi tangki yang sudah berasal dari air pencemar**. Dari rumus tangki teraduk:
`f(t) = 1 − e^(−k·t)`, dengan `k = debit / volume`.
Catatan jujur: rumus ini **mendekati 100% tapi tidak pernah tepat 100%**. Jadi "kapan 100%" kita jawab: *kapan mencapai 99% (hampir 100%)*. Notifikasi menampilkan menit menuju 90% dan 99%.

## 3. Tiga notifikasi (kebijakan proyek, bisa kamu ubah)

| Level | Pemicu | Pesan Discord |
|---|---|---|
| 1 | ≥ 10% | 🟡 **HATI-HATI** — ada air masuk |
| 2 | ≥ 50% | 🟠 **WASPADA** |
| 3 | ≥ 90% | 🔴 **BAHAYA, SEGERA CARI CELAH AIR YANG MENCEMARI DAN SEGERA TUTUP!** |

Aturan anti-alarm-palsu: level hanya naik kalau (a) Decision Tree bilang kondisi = INTRUSI_TDS dan (b) angkanya lewat batas **2 menit berturut-turut**. Level turun ke 0 setelah 5 menit kondisi NORMAL. Satu pesan per kenaikan level (bukan spam tiap menit).

Mau ubah 10/50/90? Ganti `P_LEVEL` di `swqms_ml3.py`, jalankan ulang (langkah 5).

## 4. Setup VS Code (sekali saja)

1. Install **Python 3.10+** dari python.org. **Centang "Add Python to PATH"** waktu install.
2. Install **VS Code**, lalu extension **Python** (Microsoft).
3. VS Code → *File → Open Folder* → pilih folder ini.
4. *Terminal → New Terminal*, ketik:
   ```
   pip install -r requirements.txt
   ```

## 5. Jalankan training (±20 detik)

```
python swqms_ml3.py
```
Keluar angka hasil + `model3.pkl` + `hasil_ml3.json`. Cara bacanya:
- `ML1_persen_tercemar` → **MAE** = rata-rata meleset berapa poin persen (MLR vs Random Forest pembanding).
- `ML1_sisa_menit_...` → meleset berapa menit dalam menebak waktu ke 90%.
- `notifikasi_intrusi` → `median_lead_menit`: negatif = telat, positif = lebih awal dari kejadian sebenarnya; `tidak_terdeteksi_persen` = kejadian yang lolos.
- `alarm_palsu_persen_run` → % percobaan non-intrusi yang salah bunyi.

Lalu:
```
python export_matlab.py     # bikin thingspeak/swqms_analisis_ml3.m dari model terlatih
python uji_mirror.py        # cek logika .m cocok dengan model Python
python plot_contoh.py       # grafik contoh buat laporan
```
Hasil kami: level notifikasi & kelas **cocok 100%** (7.436 jendela uji), persen/sisa menit selisih < 0,001.

## 6. Pasang di ThingSpeak (step by step)

1. ThingSpeak → **Apps → MATLAB Analysis → New** → *Custom (no starter code)*.
2. Buka `thingspeak/swqms_analisis_ml3.m`, copy semua, paste.
3. Isi bagian **PENGATURAN** paling atas:
   - `wkAn` = Write API Key **kanal analisis** (3588909)
   - `discordURL` = URL webhook Discord (Server Settings → Integrations → Webhooks)
   - `rkData` / `rkAn` = Read API Key, **hanya kalau kanal private**
4. **Uji dulu tanpa Discord:** set `KIRIM_DISCORD = false` → *Save and Run*. Lihat tulisan di *Output*:
   - "Data belum cukup / belum menutupi jendela 10 menit" → normal kalau data baru mulai; tunggu ±10–15 menit data masuk.
   - `kelas=0 level=0 ...` → jalan.
5. Set `KIRIM_DISCORD = true`.
6. **Apps → TimeControl → New**, *Recurrence: Minute, every 1 minute*, *Action: MATLAB Analysis* → pilih skrip tadi.
7. Dashboard di kanal analisis: field1 persen tercemar, field2 sisa menit ke 90%, field3 level (0–3), field4 kelas kondisi (0 normal, 1 intrusi TDS, 2 pH asam, 3 pH basa, 4 TDS tinggi stabil, 5 sensor anomali), field5 baseline TDS, field6–7 state internal (jangan dihapus), field8 status.

Hal yang perlu kamu tahu:
- Skrip mengambil data 15 menit terakhir lalu meresampel ke 1 titik/menit, jadi **interval kirim ESP32 boleh 15–60 detik**.
- Skrip **menyimpan state-nya di kanal analisis** (field3, 5, 6, 7). Jangan clear kanal itu waktu sistem jalan; kalau di-clear, baseline mulai ulang.
- Kalau Discord gagal kirim, skrip coba lagi menit berikutnya (level tidak dianggap terkirim).
- Alat mati >15 menit → skrip diam (belum ada notifikasi "alat offline"; bisa jadi tambahan).
- **Belum diuji di ThingSpeak asli** (di sini tidak ada MATLAB). Logikanya sudah diuji lewat `uji_mirror.py`, tapi tolong jalankan sekali di editor ThingSpeak seperti langkah 4 dan kabari kalau ada error. Kalau `webwrite` ke Discord ditolak, alternatifnya ThingHTTP + React (bilang saja, nanti dibantu).

## 7. Model apa saja, dan kapan retrain?

- **ML1 (regresi linear berganda / MLR):** fitur = ln(TDS−baseline), ln(laju naik TDS), ln(debit), lengkungan, plus kuadrat/silangnya → prediksi persen tercemar. Pembanding: Random Forest (lebih akurat, tapi tak muat rapi di MATLAB Analysis; MLR dipilih karena koefisiennya bisa dibaca dan ditempel).
- **ML2 (Decision Tree, 6 kelas):** menentukan jenis kondisi air. Aturannya bisa dibaca sebagai if–else di dalam file `.m`.
- **Ambang jelas:** TDS 500 ppm (batas EPA), pH 6,5–8,5 (Permenkes 2/2023), level 10/50/90% (kebijakan proyek), 2 menit persisten, reset 5 menit.
- **Retrain dengan data asli:** (1) catat data ThingSpeak saat air normal beberapa hari; (2) lakukan 10–20 uji tuang air garam/sabun dengan debit berbeda; (3) ganti data simulasi di `swqms_ml2.py` dengan CSV asli (kolom: waktu, tds, ph, suhu, debit, label); (4) jalankan langkah 5. Volume tangki `V_TANK_L` harus diganti ke volume asli.

## 8. Cara minta bantuan Claude saat belajar

Tempel error atau output ke chat dan tulis: "ini output training, artinya apa?" atau "ganti level jadi 20/60/95, dan jelaskan efeknya". Claude bisa jelasin tiap baris, ubah ambang, dan bikin ulang file `.m`.

## Opsional: versi ESP32 offline
Folder `esp32_opsional/` berisi versi C++ (`swqms_ml3.h`) kalau suatu saat ML mau jalan di gateway tanpa internet. Sudah diuji cocok dengan Python. **Tidak dipakai di alur ThingSpeak sekarang.**
