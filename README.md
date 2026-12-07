# SWQMS - Smart Water Quality Monitoring System

Kelompok 3, UNJ: Meindi Renada, Naila Shabrina, Muhammad Naufal Athallah.

Sistem peringatan dini pencemaran air berbasis IoT. Node ESP32 membaca TDS, pH, suhu, dan debit, mengirimnya lewat LoRa ke gateway, lalu gateway meneruskan ke ThingSpeak. Di cloud, MATLAB Analysis mengklasifikasikan kondisi air (Decision Tree), memperkirakan persen tercemar dan sisa waktu ke 90% (regresi linier berganda pada model tangki CSTR), dan mengirim notifikasi tiga level ke Discord.

## Alur sistem

```
Node ESP32 + sensor -> LoRa 433 MHz -> Gateway ESP32 -> Wi-Fi (HTTP POST JSON)
  -> ThingSpeak kanal data 3509969 -> React -> MATLAB Analysis
  -> ThingSpeak kanal analisis 3603806 + notifikasi Discord
```

## Struktur folder

| Folder | Isi |
|---|---|
| `sender/` | firmware node pengirim (`sender.ino`), termasuk kalibrasi pH lewat Serial Monitor |
| `gateway/` | firmware gateway (`gateway.ino`, `swqms_ml2.h`, `swqms_ml2_model.h`), antrean FIFO 240 rekaman |
| `matlab/` | skrip MATLAB Analysis `swqms_analisis_ml3.m` (kunci diganti placeholder) |
| `tests/` | sketsa uji: sensor, flow meter, dan `wifi_test.ino` (uji Wi-Fi dan ThingSpeak) |
| `data/` | ekspor CSV ThingSpeak sesi 1 sampai 2 Desember 2026 (data dan analisis) |
| `docs/` | diagram draw.io |

## Pin node (sender)

| Komponen | Pin ESP32 |
|---|---|
| TDS (A) | GPIO33 |
| pH (Po) | GPIO34 |
| DS18B20 (DAT) | GPIO32 (pull-up 4,7 k ke 3,3 V) |
| Flow YF-S201 | GPIO25 (lewat pembagi tegangan 10k/20k) |
| INA219 SDA / SCL | GPIO21 / GPIO22 |
| LoRa SCK / MISO / MOSI | GPIO18 / 19 / 23 |
| LoRa SS / RST / DIO0 | GPIO5 / 27 / 26 |

## Pin gateway (LoRa)

SS GPIO5, RST GPIO14, DIO0 GPIO4. LoRa 433 MHz, SF7, BW 125 kHz, CRC aktif.

## Cara pakai

1. Salin `gateway/secrets_example.h` menjadi `gateway/secrets.h`, lalu isi SSID hotspot (2,4 GHz), password, dan Write API Key kanal data. `secrets.h` tidak ikut repositori.
2. Uji dulu Wi-Fi dan ThingSpeak dengan `tests/wifi_test.ino` (isi tiga nilai di bagian atas file). Hasil yang benar: hotspot terlihat, terhubung, dan HTTP 200 dengan `entry_id`.
3. Upload `sender/sender.ino` ke ESP32 pengirim dan `gateway/gateway.ino` ke ESP32 penerima. File `swqms_ml2.h` dan `swqms_ml2_model.h` harus satu folder dengan `gateway.ino`.
4. Pasang skrip `matlab/swqms_analisis_ml3.m` di ThingSpeak (Apps, MATLAB Analysis), isi Read dan Write API Key serta URL webhook Discord di bagian pengaturan, lalu buat React pada kanal data agar menjalankan skrip tiap ada data baru.

## Kalibrasi pH (Serial Monitor 115200)

Buka Serial Monitor pada node, lalu ketik huruf berikut dan tekan Enter:

| Perintah | Fungsi |
|---|---|
| `7` | catat titik buffer pH 6,86 (celup probe dan tunggu stabil dulu) |
| `4` | catat titik buffer pH 4,00 |
| `s` | hitung dan simpan ke memori ESP32 |
| `p` | lihat nilai kalibrasi |
| `r` | kembali ke nilai awal |

Nilai tersimpan di memori ESP32, jadi tidak hilang walau dimatikan.

## Format paket LoRa

`ID,seq,tds,pH,suhu,flow,total,busV,mA,status` (10 kolom, teks).

Status mutu pada node: 0 = baik, 1 = perhatian, 2 = tidak layak. Tidak layak bila TDS di atas 1000 ppm, pH di luar 6,0 sampai 9,0, atau suhu di luar 5 sampai 35 °C. Interval kirim adaptif: 60 detik (baik), 30 detik (perhatian), 20 detik (tidak layak).

## Kanal ThingSpeak

Kanal data (3509969):

| Field | Isi |
|---|---|
| 1 | TDS (ppm) |
| 2 | pH |
| 3 | suhu (°C) |
| 4 | debit (mL/s) |
| 5 | RSSI LoRa (dBm) |
| 6 | SNR (dB) |
| 7 | paket hilang |
| 8 | status mutu |

Kanal analisis (3603806):

| Field | Isi |
|---|---|
| 1 | persen tercemar |
| 2 | sisa menit ke 90% |
| 3 | level notifikasi (1 HATI-HATI 10%, 2 WASPADA 50%, 3 BAHAYA 90%) |
| 4 | kelas kondisi air |
| 5 | baseline TDS |
| 6 | penghitung persistensi |
| 7 | penanda waktu data terakhir |
| 8 | status |

Kelas kondisi air: 0 NORMAL, 1 INTRUSI_TDS, 2 PH_ASAM, 3 PH_BASA, 4 TDS_TINGGI_STABIL, 5 SENSOR_ANOMALI.

## Keterbatasan saat ini

- pH belum terkalibrasi dengan buffer, sehingga kelas PH_ASAM dan PH_BASA belum dapat dipercaya penuh.
- Flow meter belum andal (debit nol pada sebagian besar pembacaan), sehingga estimasi persen tercemar valid hanya saat debit terbaca.
- Packet loss LoRa 4,7% pada sesi 1 Desember (target kurang dari 1%).
- Model dilatih pada data simulasi (Decision Tree akurasi 98,07%, MAE sisa waktu ke 90% 2,46 menit). Data nyata berlabel masih terbatas, jadi data 2 Desember (pH sekitar 3,5) tidak dipakai untuk melatih.

## Keamanan

Jangan unggah `secrets.h`, Write atau Read API Key, atau URL webhook Discord. Ganti kunci bila pernah terbuka.
