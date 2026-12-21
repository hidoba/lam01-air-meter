/* STM32F071 service companion. The host can arm only via SWD in standby.
 * The factory USART3 pins and baud rate are unchanged. No STM32 flash I/O. */
#include <stdint.h>
typedef uint32_t u32;
typedef uint8_t u8;
typedef struct {
    u32 identity,arm,active,length,reply;
    u32 age,tx,reserved,shift;
    u8 packet[260];
} Bridge;
#define B ((volatile Bridge*)0x20002000)
#define ID 0x31424d41u
#define ARM 0x31414d41u
#define REG(a) (*(volatile u32*)(a))
#define CALL(a) ((void(*)(void))((a)|1u))()
static void stop(void){
    B->active=0;B->length=0;B->arm=0;
}
void cold(void){
    stop();B->identity=ID;
    CALL(0x08001ac4);
}
void uart_init(void){
    CALL(0x08002524);
    if(B->identity==ID&&B->arm==ARM){
        B->arm=0; B->reply=0; B->age=0; B->shift=0;
        B->tx=0;B->length=0;B->active=1;
    }
}
void timer(void){
    if(B->active){
        if(++B->age>4000)stop();
        else if(B->active==2&&B->age<3500){
            /* Keep the display active during a transfer, without bypassing
             * the button, voltage checks or the MCU watchdog. */
            if(*(volatile u8*)0x200000c8==2)*(volatile uint16_t*)0x200000e0=60;
        }
    }
    CALL(0x08001ddc);
}
void pump(void){
    CALL(0x080057f0);
    if(!B->active||!(REG(0x4000481c)&128))return;
    if(B->active==1){
        if(B->age>600){stop();return;}
        if(B->tx>=4){
            if(B->age<B->tx)return;
            B->tx=0;
        }
        REG(0x40004828)=(u8)("AMU1"[B->tx]);
        if(++B->tx==4)B->tx=B->age+25;
    }else if(B->length&&B->length<=260&&B->tx<B->length){
        REG(0x40004828)=B->packet[B->tx];
        if(++B->tx==B->length){B->tx=0;B->length=0;}
    }
}
void rx(void){
    if(!B->active){CALL(0x08000184);return;}
    u32 word=(B->shift>>8)|((REG(0x40004824)&255)<<24);
    B->shift=word;
    if((word&65535)!=0x414c)return;
    if(B->active==1){
        if(word!=0x414c)return;
        B->tx=0;B->active=2;
    }
    B->age=0;B->reply=word;
    if((word>>16)>0x6000)stop();
}
/* Filter at the common send routine, including the unsolicited startup
 * notification at 0x58d0 and the power-state messages. */
void send_stock(const u8*data,u32 len){
    if(!B->active)((void(*)(const u8*,u32))0x080025f5)(data,len);
}
