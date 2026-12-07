// TES WI-FI + THINGSPEAK (sementara). Upload ke board GATEWAY, buka Serial Monitor 115200.
// Setelah selesai tes, upload lagi gateway.ino.
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>

#define WIFI_SSID    "ISI_SSID"
#define WIFI_PASS    "ISI_PASSWORD"
#define TS_WRITE_KEY "ISI_WRITE_API_KEY_KANAL_DATA"

void setup() {
  Serial.begin(115200);
  delay(1500);
  Serial.println("\n=== TES WIFI ===");

  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  delay(300);

  Serial.println("[1] Scan jaringan yang terlihat oleh ESP32 (hanya 2,4 GHz):");
  int n = WiFi.scanNetworks();
  if (n <= 0) Serial.println("    TIDAK ADA jaringan terlihat. Cek antena/board.");
  bool ketemu = false;
  for (int i = 0; i < n; i++) {
    Serial.printf("    %d) \"%s\"  RSSI %d  kanal %d\n", i + 1, WiFi.SSID(i).c_str(), WiFi.RSSI(i), WiFi.channel(i));
    if (WiFi.SSID(i) == WIFI_SSID) ketemu = true;
  }
  Serial.printf("[1] Hotspot \"%s\" %s\n", WIFI_SSID, ketemu ? "TERLIHAT" : "TIDAK TERLIHAT (band 5 GHz / hotspot mati / nama beda)");

  Serial.println("[2] Mencoba konek...");
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  unsigned long t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < 20000) { delay(500); Serial.print("."); }
  Serial.println();
  if (WiFi.status() != WL_CONNECTED) {
    Serial.printf("[2] GAGAL konek. status=%d (6 = password salah, 1 = SSID tidak ditemukan)\n", WiFi.status());
    return;
  }
  Serial.print("[2] BERHASIL. IP: "); Serial.println(WiFi.localIP());

  Serial.println("[3] Kirim 1 data uji ke ThingSpeak...");
  WiFiClientSecure klien; klien.setInsecure();
  HTTPClient http;
  if (!http.begin(klien, "https://api.thingspeak.com/update.json")) { Serial.println("[3] http.begin gagal"); return; }
  http.addHeader("Content-Type", "application/json");
  String body = String("{\"api_key\":\"") + TS_WRITE_KEY + "\",\"field1\":\"1\",\"field8\":\"0\"}";
  int kode = http.POST(body);
  String balas = http.getString();
  http.end();
  Serial.printf("[3] HTTP %d | balasan: %s\n", kode, balas.c_str());
  if (kode == 200 && balas.indexOf("entry_id") >= 0) Serial.println("[3] BERHASIL: key benar dan internet jalan");
  else if (kode == 400) Serial.println("[3] DITOLAK: Write API Key salah");
  else if (kode < 0)   Serial.println("[3] Tidak ada internet (kuota habis / hotspot tidak share data)");
  else                 Serial.println("[3] Respons lain, kirim baris ini ke Claude");
}

void loop() {}
