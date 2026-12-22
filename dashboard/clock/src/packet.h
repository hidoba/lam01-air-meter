#pragma once
#include <stdint.h>
#include <time.h>
// STM32 USART4, original handler at 0x08004CD8. Returns 0 on invalid input.
inline unsigned clockPacket(const tm &t,uint8_t (&p)[20]){
    int y=t.tm_year+1900;
    if(y<2020||y>2099||t.tm_mon<0||t.tm_mon>11||t.tm_mday<1||t.tm_mday>31||
       t.tm_wday<0||t.tm_wday>6||t.tm_hour<0||t.tm_hour>23||t.tm_min<0||
       t.tm_min>59||t.tm_sec<0||t.tm_sec>59)return 0;
    for(int i=0;i<20;i++)p[i]=0;
    p[0]=p[1]=0xa5;p[2]=p[3]=0x5a;
    p[6]=0xee;p[7]=3;p[8]=8;
    p[12]=y&255;p[13]=y>>8;p[14]=t.tm_sec;p[15]=t.tm_min;p[16]=t.tm_hour;
    p[17]=t.tm_wday?t.tm_wday:7;p[18]=t.tm_mday;p[19]=t.tm_mon+1;
    uint16_t c=0xbeaf;
    for(int i=0;i<20;i++)c+=p[i];
    p[4]=c&255;p[5]=c>>8;
    return sizeof p;
}

// The port is already configured. Even a partial packet must release TX.
template<class Port, class Release>
bool writeClock(Port& port, const uint8_t* bytes, unsigned len, Release release){
    bool complete=port.write(bytes,len)==len;
    port.flush();
    port.end();
    release();
    return complete;
}
