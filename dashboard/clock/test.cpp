#include "src/packet.h"
#include <cassert>
#include <cstdio>

int main(){
    uint8_t bytes[20];
    tm t={};
    assert(clockPacket(t,bytes)==0);
    t.tm_year=126;t.tm_mon=11;t.tm_mday=21;t.tm_hour=18;t.tm_min=42;t.tm_sec=37;
    assert(clockPacket(t,bytes)==20 && bytes[17]==7);
    t.tm_wday=1;
    assert(clockPacket(t,bytes)==20);
    assert(std::fwrite(bytes,1,20,stdout)==20);
}
