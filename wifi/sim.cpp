// Host-only harness. Uses an inherited local socket pair and a throwaway test PSK.
// No listener, no access to SPI, and no writable image files.
#include "src/service.h"
#include <openssl/ssl.h>
#include <openssl/evp.h>
#include <fstream>
#include <iostream>
#include <iomanip>
#include <signal.h>
#include <unistd.h>
#include <cassert>

struct Hash {
    EVP_MD_CTX *ctx = EVP_MD_CTX_new();
    Hash() { assert(EVP_DigestInit_ex(ctx, EVP_sha256(), nullptr)); }
    bool add(const uint8_t *p, size_t n) { return EVP_DigestUpdate(ctx,p,n); }
    bool finish(uint8_t *p) { return EVP_DigestFinal_ex(ctx,p,nullptr); }
    ~Hash() { EVP_MD_CTX_free(ctx); }
};

struct Memory {
    uint8_t data[lam::capacity];
    bool arm, corrupt;
    unsigned writes = 0;
    bool ready() { return true; }
    bool armed() { return arm; }
    void busy(bool) {}
    bool read(unsigned a, uint8_t *out) {
        assert(a < lam::capacity && a%lam::block == 0);
        memcpy(out, data+a, lam::block);
        return true;
    }
    bool replace(unsigned a, const uint8_t *in, uint8_t *) {
        assert(arm && lam::indexOf(a,true) >= 0);
        std::cout << std::hex << a << " ";
        ++writes;
        memcpy(data+a, in, lam::block);
        if (corrupt && writes == 2) data[a] ^= 0x80;
        return true;
    }
};
static Memory flash;
static unsigned testKey(SSL *, const char *name, unsigned char *key, unsigned len) {
    if (!name || strcmp(name, "lam01") || len < 32) return 0;
    memset(key, 0x42, 32);
    return 32;
}
struct Local {
    SSL *s;
    bool send(const uint8_t *p, size_t n) { return SSL_write(s,p,n)==static_cast<int>(n); }
    bool receive(uint8_t *p, size_t n) {
        while (n) {
            int k = SSL_read(s,p,n);
            if (k <= 0) return false;
            p+=k;
            n-=k;
        }
        return true;
    }
};
struct Staging {
    uint8_t sectors[lam::fullCount][lam::block];
    bool corrupt = false;
    unsigned firstReads = 0;
    bool begin(){return true;}
    bool write(unsigned i,const uint8_t *p){memcpy(sectors[i],p,lam::block);return true;}
    bool read(unsigned i,uint8_t *p){
        memcpy(p,sectors[i],lam::block);
        if(corrupt && i==0 && ++firstReads==2)p[0]^=1;
        return true;
    }
};
static lam::Service<Memory, Local, Hash, Staging> engine;
int main(int argc, char **argv) {
    assert(argc == 4);
    signal(SIGPIPE, SIG_IGN);
    alarm(20);
    std::ifstream in(argv[2],std::ios::binary);
    assert(in.read(reinterpret_cast<char *>(flash.data),sizeof flash.data));
    engine.storage.corrupt = !strcmp(argv[3],"staged-corrupt");
    flash.arm = strcmp(argv[3],"locked");
    flash.corrupt = !strcmp(argv[3],"corrupt");
    SSL_CTX *ctx = SSL_CTX_new(TLS_server_method());
    assert(ctx && SSL_CTX_set_max_proto_version(ctx,TLS1_2_VERSION));
    SSL_CTX_set_psk_server_callback(ctx, testKey);
    assert(SSL_CTX_set_cipher_list(ctx,"PSK-AES128-GCM-SHA256"));
    Local link{SSL_new(ctx)};
    SSL_set_fd(link.s,atoi(argv[1]));
    if (SSL_accept(link.s)==1) engine.serve(flash,link);
    SSL_shutdown(link.s);
    SSL_free(link.s);
    SSL_CTX_free(ctx);
    Hash hash;
    uint8_t digest[32];
    assert(hash.add(flash.data,sizeof flash.data) && hash.finish(digest));
    for (auto v : digest) std::cout << std::hex << std::setw(2) << std::setfill('0') << unsigned(v);
    std::cout << "\n";
}
