// LAM01 dedicated service adapter. Never drive an in-circuit, shared SPI bus.
#include <Arduino.h>
#include <SPI.h>
#include <WiFi.h>
#include <mbedtls/ssl.h>
#include <mbedtls/sha256.h>
#include <esp_system.h>
#include <esp_partition.h>
#include "credentials.h"
#include "service.h"

SET_LOOP_TASK_STACK_SIZE(16384);

constexpr int ENABLE_N = 4, WRITE_N = 5, BUSY_LED = 6;
constexpr int CS = 10, MOSI_PIN = 11, CLK_PIN = 12, MISO_PIN = 13;
static WiFiServer server(7443);
static bool enabled = false;
static IPAddress address;

struct Flash {
    static bool service() { return digitalRead(ENABLE_N) == LOW; }
    static void busy(bool on) { digitalWrite(BUSY_LED, on ? HIGH : LOW); }
    static void select(uint8_t cmd) {
        digitalWrite(CS, LOW);
        SPI.transfer(cmd);
    }
    static void end() { digitalWrite(CS, HIGH); }
    static void address(unsigned a) {
        SPI.transfer(a >> 16);
        SPI.transfer(a >> 8);
        SPI.transfer(a);
    }
    static uint8_t reg(uint8_t cmd) {
        select(cmd);
        auto v = SPI.transfer(0xff);
        end();
        return v;
    }
    static bool ready() {
        if (!service() || (reg(0x05) & 1)) return false;
        select(0x9f);
        uint8_t id[3];
        for (auto &b : id) b = SPI.transfer(0xff);
        end();
        return id[0] == 0xc8 && id[1] == 0x40 && id[2] == 0x17;
    }
    static bool armed() {
        return service() && digitalRead(WRITE_N) == LOW
            && !(reg(0x05) & 0x7f) && !(reg(0x35) & 0x40);
    }
    static bool read(unsigned a, uint8_t *buf) {
        if (a >= lam::capacity || a%lam::block) return false;
        select(0x03);
        address(a);
        SPI.transferBytes(nullptr, buf, lam::block);
        end();
        if (a % 0x10000 == 0) delay(1);
        return true;
    }
    static bool writeEnable() {
        select(0x06);
        end();
        return (reg(0x05) & 0x7f) == 2;
    }
    static bool waitReady() {
        uint32_t start = millis();
        while (reg(0x05) & 1) {
            if (millis() - start > 3000) return false;
            delay(1);
        }
        return !(reg(0x05) & 2);
    }
    static bool replace(unsigned a, const uint8_t *bytes, uint8_t *scratch) {
        if (lam::indexOf(a, true) < 0 || !ready() || !armed() || !writeEnable()) return false;
        select(0x20);
        address(a);
        end();
        if (!waitReady() || !read(a, scratch)) return false;
        for (unsigned i=0; i<lam::block; ++i) if (scratch[i] != 0xff) return false;
        for (unsigned i=0; i<lam::block; i+=256) {
            if (!writeEnable()) return false;
            select(0x02);
            address(a+i);
            SPI.transferBytes(bytes+i, nullptr, 256);
            end();
            if (!waitReady()) return false;
        }
        return true;
    }
};

struct Hash {
    mbedtls_sha256_context ctx;
    bool ok;
    Hash() {
        mbedtls_sha256_init(&ctx);
        ok = mbedtls_sha256_starts_ret(&ctx, 0) == 0;
    }
    bool add(const uint8_t *p, size_t n) { return ok && mbedtls_sha256_update_ret(&ctx,p,n)==0; }
    bool finish(uint8_t *out) { return ok && mbedtls_sha256_finish_ret(&ctx,out)==0; }
    ~Hash() { mbedtls_sha256_free(&ctx); }
};

struct TLS {
    mbedtls_ssl_context ssl;
    mbedtls_ssl_config cfg;
    TLS() { mbedtls_ssl_init(&ssl); mbedtls_ssl_config_init(&cfg); }
    ~TLS() { mbedtls_ssl_free(&ssl); mbedtls_ssl_config_free(&cfg); }

    static int rng(void *, unsigned char *p, size_t n) { esp_fill_random(p,n); return 0; }
    static int transmit(void *arg, const unsigned char *p, size_t n) {
        int sent = static_cast<WiFiClient *>(arg)->write(p, n);
        return sent > 0 ? sent : -1;
    }
    static int recv(void *arg, unsigned char *p, size_t n) {
        auto &c = *static_cast<WiFiClient *>(arg);
        auto start = millis();
        while (!c.available()) {
            if (!c.connected() || millis()-start > 30000) return 0;
            delay(1);
        }
        return c.read(p, n);
    }
    bool start(WiFiClient &c) {
        static const int suites[] = {MBEDTLS_TLS_PSK_WITH_AES_128_GCM_SHA256, 0};
        static const unsigned char name[] = "lam01";
        if (mbedtls_ssl_config_defaults(&cfg, MBEDTLS_SSL_IS_SERVER, MBEDTLS_SSL_TRANSPORT_STREAM,
                                       MBEDTLS_SSL_PRESET_DEFAULT)) return false;
        mbedtls_ssl_conf_rng(&cfg, rng, nullptr);
        mbedtls_ssl_conf_min_version(&cfg, MBEDTLS_SSL_MAJOR_VERSION_3, MBEDTLS_SSL_MINOR_VERSION_3);
        mbedtls_ssl_conf_ciphersuites(&cfg, suites);
        if (mbedtls_ssl_conf_psk(&cfg, PSK, sizeof PSK, name, sizeof(name)-1) ||
            mbedtls_ssl_setup(&ssl, &cfg)) return false;
        mbedtls_ssl_set_bio(&ssl, &c, transmit, recv, nullptr);
        return mbedtls_ssl_handshake(&ssl) == 0;
    }
    bool receive(uint8_t *p, size_t n) {
        while (n) {
            int k = mbedtls_ssl_read(&ssl, p, n);
            if (k <= 0) return false;
            n -= k;
            p += k;
        }
        return true;
    }
    bool send(const uint8_t *p, size_t n) {
        while (n) {
            int k = mbedtls_ssl_write(&ssl, p, n);
            if (k <= 0) return false;
            n -= k;
            p += k;
        }
        return true;
    }
};

struct Staging {
    const esp_partition_t *partition = nullptr;
    bool begin() {
        partition = esp_partition_find_first(ESP_PARTITION_TYPE_DATA,
                          static_cast<esp_partition_subtype_t>(0x40), "lam_stage");
        if (!partition || partition->size < lam::fullCount * lam::block) return false;
        for (unsigned i=0; i<lam::fullCount; ++i) {
            if (esp_partition_erase_range(partition,i*lam::block,lam::block) != ESP_OK) return false;
            if ((i & 7) == 0) delay(1);
        }
        return true;
    }
    bool write(unsigned i, const uint8_t *p) {
        return i<lam::fullCount && esp_partition_write(partition,i*lam::block,p,lam::block)==ESP_OK;
    }
    bool read(unsigned i, uint8_t *p) {
        return i<lam::fullCount && esp_partition_read(partition,i*lam::block,p,lam::block)==ESP_OK;
    }
};

static lam::Service<Flash, TLS, Hash, Staging> programmer;
static Flash chip;
static void stopService() {
    if (enabled) server.stop();
    enabled = false;
    SPI.endTransaction();
    SPI.end();
    for (int pin : {CS, CLK_PIN, MOSI_PIN, MISO_PIN}) pinMode(pin, INPUT);
    WiFi.mode(WIFI_OFF);
}
void setup() {
    Serial.begin(115200);
    pinMode(ENABLE_N, INPUT_PULLUP);
    pinMode(WRITE_N, INPUT_PULLUP);
    pinMode(BUSY_LED, OUTPUT);
    Flash::busy(false);
    delay(100);
    if (!Flash::service()) return;
    pinMode(CS, OUTPUT);
    digitalWrite(CS, HIGH);
    SPI.begin(CLK_PIN, MISO_PIN, MOSI_PIN, CS);
    SPI.beginTransaction(SPISettings(4000000, MSBFIRST, SPI_MODE0));
    if (!chip.ready()) return stopService();
    WiFi.persistent(false);
    if (JOIN_NETWORK) {
        WiFi.mode(WIFI_STA);
        WiFi.setAutoReconnect(true);
        WiFi.begin(SSID,PASSWORD);
        uint32_t started = millis();
        while (WiFi.status()!=WL_CONNECTED && millis()-started<25000 && Flash::service()) delay(100);
        if (!Flash::service() || WiFi.status()!=WL_CONNECTED) {
            stopService();
            Serial.println("Could not join configured network.");
            return;
        }
        address = WiFi.localIP();
    } else {
        WiFi.mode(WIFI_AP);
        if (!WiFi.softAP(SSID,PASSWORD,1,0,1)) return stopService();
        address = WiFi.softAPIP();
    }
    if (!Flash::service()) return stopService();
    Serial.print("LAM01 service address: ");
    Serial.println(address);
    server.begin();
    enabled = true;
}
void loop() {
    delay(5);
    if (!enabled) return;
    if (!Flash::service()) return stopService();
    if (JOIN_NETWORK && WiFi.status()!=WL_CONNECTED) return;
    if (JOIN_NETWORK && address!=WiFi.localIP()) {
        address=WiFi.localIP();Serial.print("LAM01 service address: ");Serial.println(address);
    }
    WiFiClient client = server.available();
    if (!client) return;
    client.setNoDelay(true);
    TLS channel;
    if (channel.start(client)) programmer.serve(chip, channel);
    client.stop();
}
