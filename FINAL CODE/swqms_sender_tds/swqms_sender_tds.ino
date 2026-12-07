// SWQMS - SKETCH PENGIRIM FINAL (ESP32) - DENGAN KALIBRASI pH LEWAT SERIAL MONITOR
// Sensor: pH (PH-4502C), TDS analog, suhu DS18B20, flow YF-S201, INA219, LoRa SX1278
// Library: LoRa (Sandeep Mistry), Adafruit INA219, OneWire, DallasTemperature
//
// WIRING:
//   TDS  A -> GPIO33        (+ -> 5V, - -> GND)
//   pH   Po -> GPIO34       (V+ -> 5V, G -> GND)
//   Suhu DAT -> GPIO32      (VCC 3.3V, GND, resistor 4.7k antara DAT dan 3.3V)
//   Flow kuning -> pembagi 10k/20k -> GPIO25  (merah 5V, hitam GND)
//   INA219 SDA -> GPIO21, SCL -> GPIO22       (VCC 3.3V)
//   LoRa SCK 18, MISO 19, MOSI 23, NSS 5, RST 27, DIO0 26   (VCC 3.3V saja)
//
// KALIBRASI pH (tanpa upload ulang). Buka Serial Monitor 115200, pengaturan "Newline" atau "No line ending".
//   7 = catat titik buffer pH 6,86   (celup probe, tunggu stabil, ketik 7, Enter)
//   4 = catat titik buffer pH 4,00   (bilas probe, celup, tunggu stabil, ketik 4, Enter)
//   s = hitung dan SIMPAN ke memori ESP32 (tetap ada walau dimatikan)
//   p = lihat nilai kalibrasi | r = kembali ke nilai awal | h = bantuan

#include <SPI.h>
#include <LoRa.h>
#include <Wire.h>
#include <Adafruit_INA219.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <Preferences.h>

// ---------- PIN ----------
#define PIN_PH    34
#define PIN_TEMP  32
#define PIN_TDS   33
#define PIN_FLOW  25
#define I2C_SDA   21
#define I2C_SCL   22
#define LORA_SCK  18
#define LORA_MISO 19
#define LORA_MOSI 23
#define LORA_SS    5
#define LORA_RST  27
#define LORA_DIO0 26
#define LORA_FREQ 433E6            // harus sama dengan penerima

#define NODE_ID   "SWQMS1"

// ---------- KALIBRASI ----------
const float PH7_V_DEF    = 1.42;   // nilai awal: tegangan Po di pH 7 (dipakai bila belum pernah dikalibrasi)
const float PH_SLOPE_DEF = 0.18;   // nilai awal: volt per 1 pH
const float FLOW_CAL = 7.5;        // YF-S201: Hz = 7.5 * L/min

// ---------- GLOBAL ----------
OneWire oneWire(PIN_TEMP);
DallasTemperature ds(&oneWire);
Adafruit_INA219 ina;
Preferences prefs;
float ph7V = PH7_V_DEF, phSlope = PH_SLOPE_DEF;   // nilai yang dipakai (dibaca dari memori bila ada)
float calV686 = NAN, calV400 = NAN;                // titik kalibrasi sementara
bool inaOk = false;

volatile unsigned long pulses = 0;
unsigned long lastSample = 0, lastTx = 0;
uint16_t seq = 0;                // nomor urut paket (untuk hitung paket hilang di gateway)
float totalLiter = 0;

void IRAM_ATTR onPulse() { pulses++; }

// median beberapa pembacaan (mV) agar stabil
float medianMv(int pin, int n = 15) {
  int a[31];
  if (n > 31) n = 31;
  for (int i = 0; i < n; i++) { a[i] = analogReadMilliVolts(pin); delay(5); }
  for (int i = 0; i < n - 1; i++)
    for (int j = 0; j < n - i - 1; j++)
      if (a[j] > a[j + 1]) { int t = a[j]; a[j] = a[j + 1]; a[j + 1] = t; }
  return a[n / 2];
}

// median pembacaan mentah ADC (cara yang sama dengan program tes TDS yang sudah terbukti jalan)
int medianRaw(int pin, int n = 30) {
  int a[40];
  if (n > 40) n = 40;
  for (int i = 0; i < n; i++) { a[i] = analogRead(pin); delay(10); }
  for (int i = 0; i < n - 1; i++)
    for (int j = 0; j < n - i - 1; j++)
      if (a[j] > a[j + 1]) { int t = a[j]; a[j] = a[j + 1]; a[j + 1] = t; }
  return a[n / 2];
}

// TDS (ppm): sama dengan tds_test_33.ino, ditambah kompensasi suhu dari DS18B20 (suhu tak terbaca -> 25 C)
float readTds(float suhuC, bool suhuOk) {
  int raw  = medianRaw(PIN_TDS, 30);
  float v  = raw * 3.3f / 4095.0f;
  float t  = suhuOk ? suhuC : 25.0f;
  float vc = v / (1.0f + 0.02f * (t - 25.0f));
  float tds = (133.42f * vc * vc * vc - 255.86f * vc * vc + 857.39f * vc) * 0.5f;
  return tds < 0 ? 0 : tds;
}

float readPh() {
  float v = medianMv(PIN_PH) / 1000.0f;
  return 7.0f + (ph7V - v) / phSlope;
}

// ---------- KALIBRASI pH LEWAT SERIAL ----------
// rata-rata 20 pembacaan tegangan pH; true bila stabil (selisih < 8 mV)
bool ukurTegangan(float &avg, float &spreadMv) {
  const int M = 20;
  float s = 0, mn = 1e9f, mx = -1e9f;
  for (int i = 0; i < M; i++) {
    float v = medianMv(PIN_PH) / 1000.0f;
    s += v;
    if (v < mn) mn = v;
    if (v > mx) mx = v;
  }
  avg = s / M;
  spreadMv = (mx - mn) * 1000.0f;
  return spreadMv < 8.0f;
}

void bantuanKalibrasi() {
  Serial.println(F("--- KALIBRASI pH (ketik huruf lalu Enter) ---"));
  Serial.println(F("7 = catat titik buffer pH 6,86 | 4 = catat titik buffer pH 4,00"));
  Serial.println(F("s = hitung dan simpan | p = lihat nilai | r = kembali ke nilai awal | h = bantuan"));
}

void cetakNilai() {
  Serial.printf("[KAL] PH7_V=%.4f V | PH_SLOPE=%.4f V/pH\n", ph7V, phSlope);
  if (isnan(calV686)) Serial.println(F("[KAL] titik pH 6,86: belum dicatat"));
  else Serial.printf("[KAL] titik pH 6,86: %.4f V\n", calV686);
  if (isnan(calV400)) Serial.println(F("[KAL] titik pH 4,00: belum dicatat"));
  else Serial.printf("[KAL] titik pH 4,00: %.4f V\n", calV400);
}

void handleSerial() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\r' || c == '\n' || c == ' ') continue;
    if (c == '7' || c == '4') {
      float avg, sp;
      bool ok = ukurTegangan(avg, sp);
      Serial.printf("[KAL] tegangan rata2 = %.4f V (selisih %.1f mV)\n", avg, sp);
      if (!ok) { Serial.println(F("[KAL] BELUM STABIL: tunggu 1-2 menit lagi, lalu ketik lagi")); continue; }
      if (c == '7') calV686 = avg; else calV400 = avg;
      Serial.printf("[KAL] titik pH %s dicatat: %.4f V\n", c == '7' ? "6,86" : "4,00", avg);
    } else if (c == 's') {
      if (isnan(calV686) || isnan(calV400)) {
        Serial.println(F("[KAL] catat dulu dua titik: ketik 7 (buffer 6,86) dan 4 (buffer 4,00)"));
      } else {
        float slope = (calV400 - calV686) / (6.86f - 4.00f);
        if (slope < 0.05f || slope > 0.30f) {
          Serial.printf("[KAL] GAGAL: slope %.4f V/pH di luar 0,05-0,30. Periksa buffer, bilas probe, ulangi dari awal.\n", slope);
        } else {
          phSlope = slope;
          ph7V = calV686 - 0.14f * slope;
          prefs.putFloat("ph7v", ph7V);
          prefs.putFloat("slope", phSlope);
          Serial.printf("[KAL] TERSIMPAN. PH7_V=%.4f V | PH_SLOPE=%.4f V/pH\n", ph7V, phSlope);
        }
      }
    } else if (c == 'r') {
      prefs.remove("ph7v");
      prefs.remove("slope");
      ph7V = PH7_V_DEF; phSlope = PH_SLOPE_DEF;
      calV686 = NAN; calV400 = NAN;
      Serial.println(F("[KAL] kembali ke nilai awal"));
    } else if (c == 'p') {
      cetakNilai();
    } else {
      bantuanKalibrasi();
    }
  }
}

// Status mutu (Tabel 3.4): 0 = baik, 1 = perhatian, 2 = tidak layak
int statusMutu(float tds, float ph, float suhu, bool suhuOk) {
  bool tidakLayak = (tds > 1000) || (ph < 6.0 || ph > 9.0) || (suhuOk && (suhu > 35 || suhu < 5));
  bool perhatian  = (tds > 500) || (ph < 6.5 || ph > 8.5) || (suhuOk && (suhu > 30 || suhu < 10));
  if (tidakLayak) return 2;
  if (perhatian)  return 1;
  return 0;
}

// Interval transmisi adaptif (Tabel 3.6)
unsigned long intervalMs(int status) {
  if (status == 2) return 20000;
  if (status == 1) return 30000;
  return 60000;
}

void setup() {
  Serial.begin(115200);
  delay(1000);
  Serial.println("\n=== SWQMS PENGIRIM FINAL ===");

  prefs.begin("swqms", false);
  ph7V    = prefs.getFloat("ph7v", PH7_V_DEF);
  phSlope = prefs.getFloat("slope", PH_SLOPE_DEF);
  Serial.printf("[KAL] PH7_V=%.4f V | PH_SLOPE=%.4f V/pH%s\n", ph7V, phSlope,
                prefs.isKey("ph7v") ? " (hasil kalibrasi)" : " (nilai awal, belum dikalibrasi)");
  bantuanKalibrasi();

  analogReadResolution(12);
  analogSetPinAttenuation(PIN_PH, ADC_11db);
  analogSetPinAttenuation(PIN_TDS, ADC_11db);

  pinMode(PIN_FLOW, INPUT);
  attachInterrupt(digitalPinToInterrupt(PIN_FLOW), onPulse, RISING);

  ds.begin();
  ds.setResolution(10);           // konversi lebih cepat (~190 ms)
  Serial.printf("[DS18B20] jumlah sensor: %d\n", ds.getDeviceCount());

  Wire.begin(I2C_SDA, I2C_SCL);
  inaOk = ina.begin();
  Serial.println(inaOk ? "[INA219] OK" : "[INA219] GAGAL");

  SPI.begin(LORA_SCK, LORA_MISO, LORA_MOSI, LORA_SS);
  LoRa.setPins(LORA_SS, LORA_RST, LORA_DIO0);
  if (!LoRa.begin(LORA_FREQ)) {
    Serial.println("[LoRa] GAGAL -> cek wiring & 3.3V");
    while (true) delay(1000);
  }
  LoRa.setSpreadingFactor(7);
  LoRa.setSignalBandwidth(125E3);
  LoRa.enableCrc();
  Serial.println("[LoRa] OK");

  lastSample = lastTx = millis();
}

void loop() {
  handleSerial();
  unsigned long now = millis();
  if (now - lastSample < 1000) return;
  float dt = (now - lastSample) / 1000.0f;
  lastSample = now;

  // flow
  noInterrupts(); unsigned long p = pulses; pulses = 0; interrupts();
  float flowLmin = (p / dt) / FLOW_CAL;
  totalLiter += flowLmin / 60.0f * dt;

  // suhu
  ds.requestTemperatures();
  float suhu = ds.getTempCByIndex(0);
  bool suhuOk = (suhu != DEVICE_DISCONNECTED_C);
  if (!suhuOk) suhu = -127.0f;

  // TDS (setelah suhu, untuk kompensasi)
  float tds = readTds(suhu, suhuOk);

  // pH
  float ph = readPh();

  // INA
  float busV = inaOk ? ina.getBusVoltage_V() : 0;
  float mA   = inaOk ? ina.getCurrent_mA()   : 0;

  int st = statusMutu(tds, ph, suhu, suhuOk);
  const char* stTxt = st == 0 ? "BAIK" : (st == 1 ? "PERHATIAN" : "TIDAK LAYAK");

  Serial.printf("TDS=%.0f ppm | pH=%.2f | Suhu=%.2f C%s | Flow=%.2f L/min (total %.2f L) | INA=%.2fV %.1fmA | %s\n",
                tds, ph, suhu, suhuOk ? "" : " (TIDAK TERBACA)", flowLmin, totalLiter, busV, mA, stTxt);

  // kirim LoRa sesuai interval adaptif
  if (now - lastTx >= intervalMs(st)) {
    lastTx = now;
    LoRa.beginPacket();
    // Format 10 kolom: ID,seq,tds,pH,suhu,flow,total,busV,mA,status
    LoRa.printf("%s,%u,%.0f,%.2f,%.2f,%.2f,%.2f,%.2f,%.1f,%d",
                NODE_ID, seq++, tds, ph, suhu, flowLmin, totalLiter, busV, mA, st);
    LoRa.endPacket();
    Serial.println(">> paket LoRa terkirim");
  }
}