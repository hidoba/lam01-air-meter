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
static void pump_locked(void){
    if(!B->active||!(REG(0x4000481c)&128))return;
    if(B->active==1){
        if(B->age>600){stop();return;}
        if(B->tx>=4){
            if(B->age<B->tx)return;
            B->tx=0;
        }
        // Defer a retry when a byte is already waiting for the RX interrupt.
        if(REG(0x4000481c)&32)return;
        REG(0x40004828)=(u8)("AMU1"[B->tx]);
        if(++B->tx==4)B->tx=B->age+25;
    }else if(B->length&&B->length<=260&&B->tx<B->length){
        REG(0x40004828)=B->packet[B->tx];
        if(++B->tx==B->length){B->tx=0;B->length=0;}
    }
}
void pump(void){
    CALL(0x080057f0);
    // rx() changes both active and tx on the boot ACK. Keep that transition
    // atomic with respect to the trigger test, TDR write and index update.
    u32 mask;
    __asm volatile("mrs %0, primask\n cpsid i" : "=r"(mask) :: "memory");
    pump_locked();
    __asm volatile("msr primask, %0" :: "r"(mask) : "memory");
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
/* The offline radio can return a checksummed 1006 full of FF bytes.
 * The stock ISR stages the calendar and queues action 3 for the main loop.
 * Cancel an invalid update before returning from the shared USART IRQ. */
void radio_rx(void){
    volatile u8 *const action=(volatile u8*)0x20000831;
    CALL(0x08004758);
    if(*action!=3 || *(volatile u8*)0x20000674!=0 ||
       *(volatile uint16_t*)0x20000676!=1006) return;
    const volatile u8 *const p=(const volatile u8*)0x20000630;
    static const u8 days[]={31,28,31,30,31,30,31,31,30,31,30,31};
    unsigned year=p[0]+256u*p[1], month=p[7], day=p[6];
    if(REG(0x2000062c)!=8 || year<2000 || year>2099 ||
       p[2]>59 || p[3]>59 || p[4]>23 || p[5]<1 || p[5]>7 ||
       month<1 || month>12 || day<1 ||
       day>days[month-1]+(unsigned)(month==2 && year%4==0)){
        *action=0;
        return;
    }
#ifdef WT1_CET
    /* This WT1 sends UTC+8. EU transitions occur at 01:00 UTC, or
     * 09:00 on the last Sunday of March and October on that clock. */
    // ISO weekday from the date. Jan 1, 2000 was Saturday. Count prior
    // leap years through 2099 and avoid a division helper on Cortex-M0.
    unsigned years=year-2000;
    unsigned hour=p[4], weekday=5+years+(years+3)/4+day;
    for(unsigned m=1;m<month;m++)weekday+=days[m-1]-28+(m==2 && year%4==0);
    while(weekday>7)weekday-=7;
    unsigned passed=weekday==7 ? day>=25 && hour>=9 : day>=25+weekday;
    unsigned summer=(month>3 && month<10) || (month==3 && passed) ||
                    (month==10 && !passed);
    unsigned delta=7-summer;
    if(hour<delta){
        if(year==2000 && month==1 && day==1){*action=0;return;}
        hour+=24;
        weekday=weekday==1 ? 7 : weekday-1;
        if(--day==0){
            if(--month==0){month=12;year--;}
            day=days[month-1]+(unsigned)(month==2 && year%4==0);
        }
    }
    *(volatile u8*)0x20000854=hour-delta;
    REG(0x2000085c)=weekday|(month<<8)|(day<<16)|((year-2000)<<24);
#endif
}
/* Filter at the common send routine, including the unsolicited startup
 * notification at 0x58d0 and the power-state messages. */
void send_stock(const u8*data,u32 len){
    if(!B->active)((void(*)(const u8*,u32))0x080025f5)(data,len);
}
