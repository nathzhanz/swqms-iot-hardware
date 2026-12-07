#include <SPI.h>
#include <LoRa.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <time.h>
#include "swqms_ml2.h"  // swqms_ml2.h dan swqms_ml2_model.h harus satu folder dengan file ini

// ===================== WIFI & THINGSPEAK =====================
// ISI 3 BARIS INI (tanda kutip jangan dihapus). Jangan upload file ini ke GitHub atau kirim ke orang lain setelah diisi.
#define WIFI_SSID    "iPhone"
#define WIFI_PASS    "Nathanielzas"
#define TS_WRITE_KEY "CIYMVVFJEOIIAY3B"

// ===================== PIN LORA =====================
#define LORA_SCK  18
#define LORA_MISO 19
#define LORA_MOSI 23
#define LORA_SS    5
#define LORA_RST  14
#define LORA_DIO0  4
#define LORA_FREQ 433E6

// ===================== PARAMETER =====================
#define BUF_N 240
#define TS_MIN_MS 16000UL
#define WIFI_RETRY_MS 5000UL
#define WIFI_TIMEOUT_MS 15000UL
#define HTTP_CONNECT_MS 5000
#define HTTP_TIMEOUT_MS 5000
#define NTP_VALID 1700000000L

// ===================== DATA =====================
struct Rekam {
  time_t waktu;
  bool adaTds;
  bool adaPh;
  bool adaSuhu;
  bool adaDebit;
  bool adaHilang;
  float tds;
  float ph;
  float suhu;
  float debitMlS;
  int rssi;
  float snr;
  int hilang;
  int status;
};

// ===================== GLOBAL =====================
Rekam buf[BUF_N];
SwqmsMl2 ml2;

int head = 0;
int tail = 0;
int isi = 0;

unsigned long timpaan = 0;
unsigned long paketRusak = 0;
unsigned long totalDiterima = 0;

uint16_t lastSeq = 0;
bool adaSeq = false;
unsigned long hilangTotal = 0;

unsigned long tKirimTS = 0;
unsigned long tWiFi = 0;
unsigned long tWiFiAttempt = 0;

int gagalBeruntun = 0;
int gagal400 = 0;

bool wifiOnline = false;
bool wifiAttempting = false;

// ===================== WIFI =====================
void mulaiWiFi() {
  Serial.println();
  Serial.println("[WiFi] Memulai koneksi hotspot...");

  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASS);

  wifiAttempting = true;
  tWiFiAttempt = millis();
  tWiFi = millis();
}

void cekWiFi() {
  if (WiFi.status() == WL_CONNECTED) {
    wifiAttempting = false;

    if (!wifiOnline) {
      wifiOnline = true;
      Serial.println();
      Serial.println("================================");
      Serial.println("[WiFi] BERHASIL TERHUBUNG!");
      Serial.print("[WiFi] SSID: ");
      Serial.println(WiFi.SSID());
      Serial.print("[WiFi] IP Address: ");
      Serial.println(WiFi.localIP());
      Serial.print("[WiFi] Signal RSSI: ");
      Serial.println(WiFi.RSSI());
      Serial.println("================================");
    }
    return;
  }

  if (wifiOnline) {
    wifiOnline = false;
    Serial.println();
    Serial.println("[WiFi] KONEKSI TERPUTUS!");
  }

  if (wifiAttempting && millis() - tWiFiAttempt >= WIFI_TIMEOUT_MS) {
    Serial.println("[WiFi] Timeout! Koneksi gagal.");
    WiFi.disconnect(false, false);
    wifiAttempting = false;
    tWiFi = millis();
  }

  if (!wifiAttempting && millis() - tWiFi >= WIFI_RETRY_MS) {
    Serial.println("[WiFi] Mencoba koneksi ulang...");
    WiFi.begin(WIFI_SSID, WIFI_PASS);
    wifiAttempting = true;
    tWiFiAttempt = millis();
    tWiFi = millis();
  }
}

// ===================== VALIDASI & PARSER =====================
bool angka(const String &s) {
  bool digit = false;
  for (unsigned int i = 0; i < s.length(); i++) {
    char c = s[i];
    if (c >= '0' && c <= '9') {
      digit = true;
    } else if (c != '-' && c != '+' && c != '.') {
      return false;
    }
  }
  return digit;
}

int pecah(const String &s, String *out, int maks) {
  int n = 0;
  int start = 0;
  for (int i = 0; i <= (int)s.length() && n < maks; i++) {
    if (i == (int)s.length() || s[i] == ',') {
      out[n++] = s.substring(start, i);
      start = i + 1;
    }
  }
  return n;
}

// ===================== BUFFER FIFO =====================
void simpan(const Rekam &r) {
  buf[head] = r;
  head = (head + 1) % BUF_N;

  if (isi < BUF_N) {
    isi++;
  } else {
    tail = (tail + 1) % BUF_N;
    timpaan++;
    Serial.printf("[BUF] Penuh, data terlama ditimpa. Total: %lu\n", timpaan);
  }
}

// ===================== TERIMA LORA =====================
void terimaLora() {
  int ukuran = LoRa.parsePacket();
  if (ukuran == 0) return;

  String msg;
  while (LoRa.available()) {
    msg += (char)LoRa.read();
  }

  int rssi = LoRa.packetRssi();
  float snr = LoRa.packetSnr();

  String t[10];
  int n = pecah(msg, t, 10);

  // Format 10 kolom: ID,seq,tds,pH,suhu,flow,total,busV,mA,status
  // -> ambil TDS, lalu geser kolom supaya sama dengan format 9 kolom
  bool adaTdsPkt = false;
  float tdsVal = 0;
  if (n == 10) {
    if (angka(t[2])) {
      tdsVal = t[2].toFloat();
      adaTdsPkt = (tdsVal >= 0 && tdsVal <= 5000);
    }
    for (int i = 2; i < 9; i++) t[i] = t[i + 1];
    n = 9;
  }

  if (n != 8 && n != 9) {
    paketRusak++;
    Serial.printf("[RX] Format tidak sesuai (%d kolom): %s\n", n, msg.c_str());
    return;
  }

  int o = (n == 9) ? 1 : 0;

  if (!angka(t[7 + o])) {
    paketRusak++;
    Serial.println("[RX] Status tidak valid!");
    return;
  }

  Rekam r;
  r.waktu = 0;
  r.adaTds = adaTdsPkt;
  r.tds = tdsVal;
  r.adaPh = false;
  r.adaSuhu = false;
  r.adaDebit = false;
  r.adaHilang = false;
  r.ph = 0;
  r.suhu = 0;
  r.debitMlS = 0;
  r.hilang = 0;
  r.rssi = rssi;
  r.snr = snr;
  r.status = t[7 + o].toInt();

  // pH
  if (angka(t[1 + o])) {
    float v = t[1 + o].toFloat();
    if (v >= 0 && v <= 14) {
      r.ph = v;
      r.adaPh = true;
    }
  }

  // Suhu
  if (angka(t[2 + o])) {
    float v = t[2 + o].toFloat();
    if (v > -100 && v < 125) {
      r.suhu = v;
      r.adaSuhu = true;
    }
  }

  // Debit (L/menit dari pengirim -> mL/detik)
  if (angka(t[3 + o])) {
    float v = t[3 + o].toFloat();
    if (v >= 0) {
      r.debitMlS = v * 1000.0f / 60.0f;
      r.adaDebit = true;
    }
  }

  // Paket hilang (dari nomor urut)
  if (o == 1 && angka(t[1])) {
    uint16_t seq = (uint16_t)t[1].toInt();

    if (adaSeq) {
      uint16_t celah = (uint16_t)(seq - lastSeq - 1);
      if (celah < 1000) {
        hilangTotal += celah;
      }
    }

    lastSeq = seq;
    adaSeq = true;
    r.adaHilang = true;
    r.hilang = (int)hilangTotal;
  }

  // Waktu NTP
  time_t sekarang = time(nullptr);
  r.waktu = (sekarang > NTP_VALID) ? sekarang : 0;

  totalDiterima++;

  // ML2 di ESP32: butuh TDS, pH, suhu, debit. Setelah 10 paket, status (field8) diputuskan ML.
  bool adaMl = r.adaTds && r.adaPh && r.adaSuhu && r.adaDebit;
  if (adaMl) {
    ml2.tambah(millis() / 1000.0, r.tds, r.ph, r.suhu, r.debitMlS);
    if (ml2.hasil().siap) r.status = ml2.hasil().status;   // 0 baik, 1 perlu perhatian, 2 tidak layak
  }

  simpan(r);

  // Tampilan Serial
  Serial.println();
  Serial.println("================================");
  Serial.printf("[RX] %s\n", msg.c_str());
  Serial.printf("RSSI: %d dBm | SNR: %.1f dB\n", rssi, snr);
  Serial.printf("TDS: %s ppm\n", r.adaTds ? String(r.tds, 0).c_str() : "-");
  Serial.printf("pH: %s\n", r.adaPh ? String(r.ph, 2).c_str() : "-");
  Serial.printf("Suhu: %s\n", r.adaSuhu ? String(r.suhu, 2).c_str() : "-");
  Serial.printf("Debit: %s mL/s\n", r.adaDebit ? String(r.debitMlS, 1).c_str() : "-");
  Serial.printf("Status: %d\n", r.status);

  if (adaMl) {
    const Ml2Hasil &h = ml2.hasil();
    const char *namaKelas[] = {"NORMAL", "INTRUSI_TDS", "PH_ASAM", "PH_BASA", "TDS_TINGGI_STABIL", "SENSOR_ANOMALI"};
    const char *namaLevel[] = {"-", "WASPADA", "SIAGA", "AWAS"};
    if (h.siap) {
      Serial.printf("ML2: kelas=%s | t_kritis=%s mnt | level=%s | status=%d\n",
        namaKelas[h.kelas],
        h.tKritisMenit >= 0 ? String(h.tKritisMenit, 1).c_str() : "-",
        namaLevel[h.level], h.status);
    } else {
      Serial.println("ML2: mengumpulkan 10 paket pertama...");
    }
  }

  Serial.printf("Paket hilang: %s\n", r.adaHilang ? String(r.hilang).c_str() : "-");
  Serial.printf("Buffer: %d/%d\n", isi, BUF_N);
  Serial.printf("Total diterima: %lu | Rusak: %lu\n", totalDiterima, paketRusak);
  Serial.println("================================");
}

// ===================== KIRIM KE THINGSPEAK =====================
// POST JSON (tidak ada karakter URL yang bisa salah encode).
// kode400 = true bila server menolak bentuk datanya (HTTP 400).
bool kirimRekam(const Rekam &r, bool &kode400) {
  kode400 = false;

  String body = "{\"api_key\":\"";
  body += TS_WRITE_KEY;
  body += "\"";

  if (r.adaTds)   body += ",\"field1\":\"" + String(r.tds, 0) + "\"";
  if (r.adaPh)    body += ",\"field2\":\"" + String(r.ph, 2) + "\"";
  if (r.adaSuhu)  body += ",\"field3\":\"" + String(r.suhu, 2) + "\"";
  if (r.adaDebit) body += ",\"field4\":\"" + String(r.debitMlS, 1) + "\"";

  body += ",\"field5\":\"" + String(r.rssi) + "\"";
  body += ",\"field6\":\"" + String(r.snr, 1) + "\"";

  if (r.adaHilang) body += ",\"field7\":\"" + String(r.hilang) + "\"";

  body += ",\"field8\":\"" + String(r.status) + "\"";

  // Timestamp UTC (hanya bila jam NTP sudah valid)
  if (r.waktu > NTP_VALID) {
    char ts[32];
    struct tm tmv;
    gmtime_r(&r.waktu, &tmv);
    strftime(ts, sizeof(ts), "%Y-%m-%d %H:%M:%S +0000", &tmv);
    body += ",\"created_at\":\"";
    body += ts;
    body += "\"";
  }

  body += "}";

  // Cetak isi kiriman TANPA key (aman dikirim ke orang lain saat minta bantuan)
  int ik = body.indexOf("\",\"field");
  Serial.print("[TS] Data: ");
  Serial.println(ik > 0 ? body.substring(ik + 1) : body);

  WiFiClientSecure klien;
  klien.setInsecure();

  HTTPClient http;
  http.setConnectTimeout(HTTP_CONNECT_MS);
  http.setTimeout(HTTP_TIMEOUT_MS);

  if (!http.begin(klien, "https://api.thingspeak.com/update.json")) {
    Serial.println("[TS] http.begin gagal!");
    return false;
  }

  http.addHeader("Content-Type", "application/json");

  Serial.println("[TS] Mengirim data...");

  int kode = http.POST(body);
  String balas = (kode > 0) ? http.getString() : String("");
  http.end();
  balas.trim();

  if (balas.length() > 120) balas = balas.substring(0, 120) + "...";

  // Berhasil bila 200 dan balasan memuat entry_id (JSON) atau angka > 0
  bool ok = (kode == 200 && (balas.indexOf("entry_id") >= 0 || balas.toInt() > 0));
  kode400 = (kode == 400);

  Serial.printf("[TS] HTTP %d | Balasan: '%s' | %s\n", kode, balas.c_str(), ok ? "BERHASIL" : "GAGAL");

  return ok;
}

void kirimTertua() {
  tKirimTS = millis();

  bool k400 = false;

  if (kirimRekam(buf[tail], k400)) {
    tail = (tail + 1) % BUF_N;
    isi--;
    gagalBeruntun = 0;
    gagal400 = 0;
    Serial.printf("[TS] Berhasil. Sisa antrean: %d\n", isi);

  } else if (k400) {
    // Server menolak bentuk data ini. Jangan sampai antrean macet selamanya.
    gagal400++;
    Serial.printf("[TS] Ditolak (HTTP 400) %d/3\n", gagal400);

    if (gagal400 >= 3) {
      Serial.println("[TS] Rekam ini dibuang agar antrean tidak macet.");
      tail = (tail + 1) % BUF_N;
      isi--;
      gagal400 = 0;
    }

  } else {
    gagalBeruntun++;
    Serial.printf("[TS] Gagal berturut-turut: %d\n", gagalBeruntun);

    if (gagalBeruntun >= 3) {
      Serial.println("[TS] 3 kali gagal. Memeriksa koneksi WiFi...");
      WiFi.disconnect(false, false);
      wifiOnline = false;
      wifiAttempting = false;
      tWiFi = millis();
      gagalBeruntun = 0;
    }
  }
}

// ===================== INISIALISASI LORA =====================
void initLoRa() {
  SPI.begin(LORA_SCK, LORA_MISO, LORA_MOSI, LORA_SS);
  LoRa.setPins(LORA_SS, LORA_RST, LORA_DIO0);

  bool ok = false;

  for (int i = 1; i <= 5 && !ok; i++) {
    Serial.printf("[LoRa] Memulai modul (%d/5)...\n", i);
    ok = LoRa.begin(LORA_FREQ);

    if (!ok) {
      Serial.println("[LoRa] Gagal. Periksa wiring dan supply 3.3V.");
      delay(5000);
    }
  }

  if (!ok) {
    Serial.println("[LoRa] Gagal 5 kali. Restart ESP32.");
    ESP.restart();
  }

  LoRa.setSpreadingFactor(7);
  LoRa.setSignalBandwidth(125E3);
  LoRa.setCodingRate4(5);
  LoRa.enableCrc();

  Serial.println("[LoRa] BERHASIL DIINISIALISASI!");
}

// ===================== SETUP & LOOP =====================
void setup() {
  Serial.begin(115200);
  delay(1000);

  Serial.println();
  Serial.println("================================");
  Serial.println("     SWQMS GATEWAY FINAL");
  Serial.println("================================");

  mulaiWiFi();

  configTime(0, 0, "pool.ntp.org", "time.google.com");

  initLoRa();

  Serial.println();
  Serial.println("[SYSTEM] Gateway siap bekerja.");
}

void loop() {
  terimaLora();
  cekWiFi();

  if (isi > 0 && WiFi.status() == WL_CONNECTED && millis() - tKirimTS >= TS_MIN_MS) {
    kirimTertua();
  }
}