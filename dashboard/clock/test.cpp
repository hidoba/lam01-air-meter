#include "src/packet.h"
#include <cassert>
#include <cstdio>
#include <initializer_list>

int main(int argc, char **){
    uint8_t bytes[20];
    tm t={};
    assert(clockPacket(t,bytes)==0);
    t.tm_year=126;t.tm_mon=11;t.tm_mday=21;t.tm_hour=18;t.tm_min=42;t.tm_sec=37;
    assert(clockPacket(t,bytes)==20 && bytes[17]==7);
    t.tm_wday=1;
    assert(clockPacket(t,bytes)==20);
    for(unsigned n : {0u,19u,20u}){
        struct Mock {
            unsigned n;
            bool flushed=false,ended=false;
            unsigned write(const uint8_t*,unsigned){return n;}
            void flush(){flushed=true;}
            void end(){assert(flushed);ended=true;}
        } serial{n};
        bool released=false;
        bool sent=writeClock(serial,bytes,20,[&]{assert(serial.ended);released=true;});
        assert(released&&sent==(n==20));
    }
    if(argc==1){
        assert(std::fwrite(bytes,1,20,stdout)==20);
        return 0;
    }
    // Noon UTC on January 1 and July 1, expressed in the WT1 wire zone.
    for(time_t utc : {time_t(1767268800),time_t(1782907200)}){
        tm wire={};
        assert(localtime_r(&utc,&wire));
        assert(clockPacket(wire,bytes)==20);
        assert(std::fwrite(bytes,1,20,stdout)==20);
    }
}
