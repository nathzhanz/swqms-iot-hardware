# SWQMS IoT Hardware - Kelompok 3 UNJ

**Estimasi Waktu Kritis Kualitas Air Berbasis Parameter TDS, pH, dan Flow Meter pada Cloud Computing**
Meindi Renada, Naila Shabrina, Muhammad Naufal Athallah - Universitas Negeri Jakarta

Sistem peringatan dini pencemaran air: sensor di lapangan -> LoRa -> gateway -> ThingSpeak -> ML (MATLAB) -> notifikasi Discord.

## Alur

```
ESP32 sender (TDS, pH, suhu, flow, INA219)
   -> LoRa 433 MHz (SF7, BW125k, CRC)
ESP32 gateway (WiFi)  --POST JSON-->  ThingSpeak kanal DATA (3509969)
   -> React (saat data masuk) -> MATLAB Analysis "SWQMS ML"
   -> ThingSpeak kanal ANALISIS (3603806)  +  Discord webhook
```

## Struktur folder

| Folder | Isi |
|---|---|
| `sender/` | firmware sender (TDS GPIO33, pH GPIO34, DS18B20 GPIO32, flow GPIO25, INA219 SDA21/SCL22, LoRa) |
| `gateway/` | firmware gateway + model ML ringan (`swqms_ml2.h`, `swqms_ml2_model.h`), kredensial lewat `secrets.h` |
| `ml/` | training & uji ML (Python) + `ambil_thingspeak.py` (ambil data asli) |
| `ml/matlab/` | skrip MATLAB Analysis untuk ThingSpeak |
| `tests/` | sketch uji per sensor |
| `docs/` | diagram arsitektur (drawio) |

## Cara pakai

1. **Gateway:** salin `gateway/secrets_example.h` menjadi `gateway/secrets.h`, isi `WIFI_SSID`, `WIFI_PASS`, `TS_WRITE_KEY`. File ini diabaikan git.
2. Upload `sender/sender.ino` ke ESP32 sender dan `gateway/gateway.ino` ke ESP32 gateway (library: LoRa, DallasTemperature, OneWire, Adafruit INA219).
3. **ThingSpeak:** buat MATLAB Analysis dari `ml/matlab/swqms_analisis_ml3.m`, isi bagian PENGATURAN (`wkAn`, `discordURL`, kunci baca bila kanal private). Pasang **React** pada kanal data (saat data masuk) -> jalankan analisis tsb. Jangan klik Run manual saat React aktif (batas tulis 15 detik).
4. **Python (opsional):** `py -m pip install -r ml/requirements.txt`, lalu `py ml/swqms_ml3.py` untuk melatih ulang, `py ml/ambil_thingspeak.py feeds.csv` untuk memutar ulang data asli.

## Paket LoRa (10 kolom) dan field ThingSpeak

Kanal data: field 1 TDS (ppm), 2 pH, 3 suhu (C), 4 debit (mL/s), 5-7 daya/tegangan/arus, 8 status.
Kanal analisis (8 field): 1 persen tercemar, 2 sisa menit ke 90%, 3 level (0-3), 4 kelas, 5 baseline TDS, 6 penghitung (pack), 7 penanda waktu, 8 status.

## Machine learning (v3)

- **Jendela** 10 menit, 9 fitur: TDS, kemiringan, kelengkungan, rstd, lonjakan maks, pH, kemiringan pH, suhu, debit.
- **Decision Tree** -> 6 kelas: NORMAL, INTRUSI TDS, PH ASAM, PH BASA, TDS TINGGI STABIL, SENSOR ANOMALI.
- **MLR** pada logit(f) -> persen air tercemar; waktu ke 90% / 99% dari model tangki `f(t) = 1 - e^(-kt)`, `k = Q/V`, V = 20 L.
- **Notifikasi Discord 3 level:** HATI-HATI (10%), WASPADA (50%), BAHAYA (90%) + pesan saat kondisi berubah / kembali normal.

Catatan: model dilatih dari simulasi; penyesuaian dengan data asli (`PH_OFFSET`, cabang pohon) masih sementara. pH perlu kalibrasi (buffer 7 dan 4/10).

## Keamanan

Jangan commit `secrets.h`, write key, atau URL webhook. Bila pernah tertulis di kode/chat, ganti (rotate) kunci dan webhook-nya.
