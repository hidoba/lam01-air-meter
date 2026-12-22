#pragma once
#include <stdint.h>
#include <string.h>

// The transport takes no addresses or SPI commands from the wire.
// Artwork first, then its directory, the app, and the root header last.
namespace lam {
constexpr unsigned block = 4096, capacity = 8388608, count = 18;
constexpr unsigned artStart = 0x500000, artEnd = 0x690000;
constexpr unsigned artCount = (artEnd - artStart) / block;
constexpr unsigned fullCount = artCount + 1 + count;

inline unsigned slot(unsigned i, bool full = false) {
    if (full) {
        if (i < artCount) return artStart + block * i;
        if (i == artCount) return 0x27000;
        i -= artCount + 1;
    }
    return i == 17 ? 0x24000 : 0x133000 + block * i;
}
inline int indexOf(unsigned a, bool full = false) {
    if (full && a >= artStart && a < artEnd && a % block == 0)
        return (a - artStart) / block;
    if (full && a == 0x27000) return artCount;
    const int app = a == 0x24000 ? 17 : a >= 0x133000 && a < 0x144000 && a % block == 0
                  ? static_cast<int>((a - 0x133000) / block) : -1;
    return app < 0 ? -1 : app + (full ? artCount + 1 : 0);
}

template<class Flash, class Link, class Hash, class Storage>
struct Service {
    alignas(4) uint8_t staged[count][block], buf[block], replacement[block];
    uint8_t source[32], target[32], verified[fullCount][32];
    Storage storage;
    bool full = false;

    bool stagedRead(unsigned i) {
        if (full) return storage.read(i, replacement);
        memcpy(replacement, staged[i], block);
        return true;
    }

    bool check(Flash &flash, bool before) {
        Hash live, next;
        uint8_t digest[32];
        for (unsigned a = 0; a < capacity; a += block) {
            if (!flash.read(a, buf) || !live.add(buf, block)) return false;
            if (before) {
                const int i = indexOf(a, full);
                if (i >= 0) {
                    Hash sector;
                    if (!stagedRead(i) || !sector.add(replacement,block)
                        || !sector.finish(verified[i])) return false;
                }
                if (!next.add(i < 0 ? buf : replacement, block)) return false;
            }
        }
        if (!live.finish(digest) || memcmp(digest, before ? source : target, 32)) return false;
        return !before || (next.finish(digest) && !memcmp(digest, target, 32));
    }

    bool commit(Flash &flash) {
        const unsigned n = full ? fullCount : count;
        for (unsigned i = 0; i < n; ++i) {
            const unsigned a = slot(i, full);
            Hash sector;
            uint8_t digest[32];
            if (!stagedRead(i) || !sector.add(replacement,block) || !sector.finish(digest)
                || memcmp(digest,verified[i],32) || !flash.read(a, buf)) return false;
            if (!memcmp(buf, replacement, block)) continue;
            if (!flash.replace(a, replacement, buf) || !flash.read(a, buf)
                || memcmp(buf, replacement, block)) return false;
        }
        return check(flash, false);
    }

    void serve(Flash &flash, Link &link) {
        unsigned reads = 0;
        bool attempted = false;
        uint8_t cmd;
        while (link.receive(&cmd, 1) && flash.ready()) {
            if (cmd == 'I') {
                const uint8_t id[] = {'L','A','M','0','1',0xc8,0x40,0x17,uint8_t(flash.armed())};
                if (!link.send(id, sizeof id)) return;
            } else if (cmd == 'R') {
                for (unsigned a = 0; a < capacity; a += block)
                    if (!flash.read(a, buf) || !link.send(buf, block)) return;
                ++reads;
            } else if ((cmd == 'P' || cmd == 'A') && !attempted && reads == 2 && flash.armed()) {
                attempted = true;
                full = cmd == 'A';
                if (!link.receive(source, 32) || !link.receive(target, 32)) return;
                if (full && !storage.begin()) return;
                for (unsigned i = 0; i < (full ? fullCount : count); ++i) {
                    if (!link.receive(replacement, block)) return;
                    if (full) {
                        if (!storage.write(i, replacement)) return;
                    } else memcpy(staged[i], replacement, block);
                }
                if (!check(flash, true) || !flash.armed()) {
                    cmd = 'E';
                    link.send(&cmd, 1);
                    return;
                }
                cmd = 'S';
                if (!link.send(&cmd, 1) || !link.receive(&cmd, 1) || cmd != 'C'
                    || !flash.ready() || !flash.armed()) return;
                // From this point the ESP completes locally even if Wi-Fi disappears.
                flash.busy(true);
                bool ok = commit(flash);
                flash.busy(false);
                cmd = ok ? 'V' : 'E';
                if (!link.send(&cmd, 1) || !ok) return;
            } else return;
        }
    }
};
}
