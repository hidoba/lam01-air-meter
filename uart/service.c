/* LAM01 BT1 service. Runs from DDR after SPI init and before mounting MINFS.
 * No host-provided addresses. Recovery never rewrites either boot stage. */
#include "mac.h"
#define REG(a) (*(volatile u32 *)(a))
#define UART(x) REG(0x01c25800+(x))
#define KEY ((const u8*)0x80407fc0)
#define SECTOR 4096u
#define SIZE (18*SECTOR)
#define JOURNAL 0x6a0000u
#define MAGIC 0x31554d41u
#define MARK 0x314a4d41u
#define GO 0x31574d41u
#define ACK 0x414c
#define STAGE ((Stage*)0x81000000)
#define CURRENT ((u8*)0x81100000)
#define CHECK ((u8*)0x81200000)
typedef struct {
    u32 mark;
    u32 source[8];
    u32 reserved[7];
    u8 data[SIZE];
    u32 tag[8];
} Stage;
_Static_assert(sizeof(Stage)==SIZE+96,"stage layout");
static int same(const void*a,const void*b,unsigned n){
    const u8 *p=a,*q=b;
    unsigned diff=0;
    for(unsigned i=0;i<n;i++)diff|=p[i]^q[i];
    return diff==0;
}
static u32 address(unsigned i){return i==17?0x24000:0x133000+i*SECTOR;}
/* BT1's SPI exchange. Avoid unbounded page-program polling. */
static int spi(unsigned n,const u8*cmd,unsigned count,u8*out){
    return ((int(*)(unsigned,const u8*,unsigned,u8*))0x8040bb58)(n,cmd,count,out)==0;
}
static int read_sector(unsigned a,u8*p){
    return ((int(*)(unsigned,unsigned,u8*))0x8040c218)(a/512,8,p)==0;
}
static int ready(void){
    u8 cmd=5,status;
    for(int i=0;i<500000;i++){
        if(!spi(1,&cmd,1,&status))return 0;
        if(!(status&1))return 1;
    }
    return 0;
}
static int program(unsigned a,const u8*p){
    u8 wren=6,cmd[260];
    cmd[0]=p?2:0x20;cmd[1]=a>>16;cmd[2]=a>>8;cmd[3]=a;
    if(p)for(int i=0;i<256;i++)cmd[4+i]=p[i];
    return spi(1,&wren,0,0)&&spi(p?260:4,cmd,0,0)&&ready();
}
static int store(unsigned a,const u8*p){
    if(!read_sector(a,CHECK))return 0;
    if(same(p,CHECK,SECTOR))return 1;
    if(!program(a,0))return 0;
    for(unsigned i=0;i<SECTOR;i+=256)if(!program(a+i,p+i))return 0;
    return read_sector(a,CHECK)&&same(p,CHECK,SECTOR);
}
static int signed_stage(Stage*s){
    u32 tag[8];
    if(s->mark!=MARK)return 0;
    mac(tag,KEY,(u8*)s,SIZE+64);
    return same(tag,s->tag,32);
}
static int allowed(Stage*s){
    u32 hash[8];
    if(!signed_stage(s))return 0;
    for(int i=0;i<18;i++)if(!read_sector(address(i),CURRENT+i*SECTOR))return 0;
    mac(hash,KEY,CURRENT,SIZE);
    const u8 *h=s->data+17*SECTOR;
    unsigned len=h[0x794]+256u*h[0x795]+65536u*h[0x796];
    return same(hash,s->source,32)&&len>5&&len<=67892&&!h[0x797]
        &&same(s->data+0x1a8,"\x5d\x00\x80\x00\x00",5)
        &&same(CURRENT,s->data,0x1a8)
        &&same(CURRENT+0x10adc,s->data+0x10adc,0x524)
        &&same(CURRENT+17*SECTOR,h,0x794)
        &&same(CURRENT+17*SECTOR+0x798,h+0x798,SECTOR-0x798);
}
static int clear_marker(void){
    if(!program(JOURNAL,0)||!read_sector(JOURNAL,CHECK))return 0;
    for(unsigned i=0;i<SECTOR;i++)if(CHECK[i]!=0xff)return 0;
    return 1;
}
static int publish(Stage*s){
    if(!signed_stage(s)||s->reserved[0]!=1)return 0;
    for(int i=0;i<18;i++)if(!store(address(i),s->data+i*SECTOR))return 0;
    return clear_marker();
}
static int recovery(Stage*s,int required){
    if(!read_sector(JOURNAL,CHECK))return 0;
    int committed=same(CHECK,"AMJ1",4);
    if(!committed){
        if(required)return 0;
        unsigned i=1;
        while(i<SECTOR&&CHECK[i]==CHECK[0])i++;
        if(i==SECTOR&&(CHECK[0]==0||CHECK[0]==0xff))return 1;
    }
    if(!read_sector(JOURNAL+19*SECTOR,CHECK))return 0;
    for(int i=0;i<64;i++)((u8*)s)[i]=CHECK[i];
    for(int i=0;i<32;i++)((u8*)s->tag)[i]=CHECK[64+i];
    for(int i=0;i<18;i++)
        if(!read_sector(JOURNAL+(i+1)*SECTOR,s->data+i*SECTOR))return 0;
    if(!committed){
        // A torn marker is never permission to publish. Only resume
        // normal boot if the entire active image is a known endpoint.
        if(!signed_stage(s)||s->reserved[0]!=1)return 0;
        for(int i=0;i<18;i++)if(!read_sector(address(i),CURRENT+i*SECTOR))return 0;
        u32 hash[8];
        mac(hash,KEY,CURRENT,SIZE);
        if(!same(hash,s->source,32)&&!same(CURRENT,s->data,SIZE))return 0;
        return clear_marker();
    }
    return publish(s);
}
/* Keep the commit marker in its own erase sector. Even an interrupted
 * final erase cannot corrupt metadata needed to repeat publication. */
static int journal(Stage*s){
    for(int i=0;i<18;i++)
        if(!store(JOURNAL+(i+1)*SECTOR,s->data+i*SECTOR))return 0;
    for(unsigned i=0;i<SECTOR;i++)CURRENT[i]=0xff;
    for(int i=0;i<64;i++)CURRENT[i]=((u8*)s)[i];
    for(int i=0;i<32;i++)CURRENT[64+i]=((u8*)s->tag)[i];
    // Stage both authenticated endpoints before the first marker erase.
    if(!store(JOURNAL+19*SECTOR,CURRENT)||!clear_marker())return 0;
    for(unsigned i=4;i<256;i++)CURRENT[i]=0xff;
    return program(JOURNAL,CURRENT)&&read_sector(JOURNAL,CHECK)
        &&same(CHECK,s,4)&&recovery(s,1);
}
__attribute__((noinline)) static int getbyte(unsigned budget){
    while(budget--){
        u32 lsr=UART(20);
        if(lsr&1){int c=UART(0)&255;return lsr&14?-1:c;}
    }
    return -1;
}
__attribute__((noinline)) static int respond(unsigned n){
    u32 v=ACK|(n<<16);
    for(int i=0;i<4;i++){
        unsigned left=1000000;
        while(!(UART(20)&32))if(!--left)return 0;
        UART(0)=v&255;v>>=8;
    }
    return 1;
}
static int receive(Stage*s){
    if(!respond(0))return 0;
    for(unsigned seq=0;seq<289;seq++){
        u8 buf[260];
        unsigned crc=0xffff;
        for(int i=0;i<260;i++){
            int b=getbyte(i?1000000:40000000);
            if(b<0)return 0;
            buf[i]=b;
            if(!seq&&i==1&&buf[0]==255&&b==255)return respond(0x6001);
            if(i<258){
                crc^=b<<8;
                for(int j=0;j<8;j++)crc=(crc<<1)^((crc&0x8000)?0x1021:0);
            }
        }
        if((crc&65535)!=(buf[258]+256u*buf[259])||seq!=(buf[0]+256u*buf[1]))return 0;
        unsigned offset=seq*256;
        for(unsigned j=0;j<256&&offset+j<sizeof(Stage);j++)((u8*)s)[offset+j]=buf[2+j];
        if(seq<288&&!respond(seq+1))return 0;
    }
    if(!allowed(s)||!respond(0x6000))return 0;
    u32 token=0;
    for(int i=0;i<4;i++){
        int b=getbyte(80000000);
        if(b<0)return 0;
        token=(token>>8)|((u32)b<<24);
    }
    if(token==0x31584d41)return respond(0x6001); /* AMX1, verify only */
    if(token!=GO||s->reserved[0]!=1)return 0;
    if(!journal(s))return -1;
    respond(0x6002);
    return 1;
}
static int service(void){
    u8 cmd=0x9f,id[3];
    if(!ready()||!spi(1,&cmd,3,id)||!same(id,"\xc8\x40\x17",3))return 0;
    if(!recovery(STAGE,0))return 0;
    /* Match the factory UART clock setup at b0f0, on port 2. */
    u32 gate=REG(0x1c20068),reset=REG(0x1c202d0);
    u32 tx=REG(0x1c20890),rx=REG(0x1c20894);
    REG(0x1c202d0)=reset|(1u<<22);
    REG(0x1c20068)=gate|(1u<<22);
    REG(0x1c20890)=(tx&0x8fffffff)|0x30000000;
    REG(0x1c20894)=(rx&~7u)|3;
    UART(4)=0;UART(12)=0x83;UART(0)=664&255;UART(4)=664>>8;UART(12)=3;UART(8)=7;
    int success=1;
    u32 trigger=0;
    for(unsigned i=0;i<160;i++){
        int b=getbyte(150000);
        if(b<0)continue;
        trigger=(trigger>>8)|((u32)b<<24);
        if(trigger==MAGIC){
            int r=receive(STAGE);
            if(r<=0)respond(0x7fff);
            if(r<0)success=0;
            break;
        }
    }
    for(unsigned n=0;n<1000000&&!(UART(20)&64);n++){}
    REG(0x1c20890)=tx;REG(0x1c20894)=rx;
    REG(0x1c20068)=gate;REG(0x1c202d0)=reset;
    return success;
}
__attribute__((section(".entry"))) int start(void){
    if(!service())return ((int(*)(void))0x80409520)(); /* factory USB recovery */
    return ((int(*)(void))0x8040d128)();
}
