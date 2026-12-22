/* app_root.axf, specific to the verified LAM01 image. ARM mode, ARM EABI.
 * The existing shell owns the layer, UART thread and board power lifecycle.
 * Function addresses are app virtual addresses, NOT offsets in SPI NOR. */
#include "ui.h"
typedef struct { u32 msg,src,win,key,arg,extra,reserved; } Msg;
typedef struct { u32 layer,unused,font; } Attr;
typedef struct {
    Attr *attr;
    u32 seq;
    Screen screen;
    u8 *art;
    u32 art_size;
    unsigned shutdown, poll_ticks;
    int partial,dirty,backlight,activity,pending_light;
} Window;
typedef struct { volatile u32 sequence; volatile u8 buf[26]; } Mailbox;
/* Reuse the retired purifier layout table. Only the old d958 accessor pointed here. */
#define BOX ((Mailbox *)0x38ac8u)
#define GUI(off) (*(u32 volatile *)(0xe1800000u+(off)))
#define ONE(off,a) ((u32(*)(u32))GUI(off))((u32)(a))
#define TWO(off,a,b) ((u32(*)(u32,u32))GUI(off))((u32)(a),(u32)(b))
#define THREE(off,a,b,c) ((u32(*)(u32,u32,u32))GUI(off))((u32)(a),(u32)(b),(u32)(c))
static void *alloc(u32 n){return ((void *(*)(u32))0x59c4u)(n);}
static void release(void *p,u32 n){((void(*)(void*,u32))0x59f4u)(p,n);}
static void command(int cmd,int a,int b){((void(*)(int,int,int))0xbe84u)(cmd,a,b);}
static void poll(void){command(1,0,0);}
/* The factory MATRIX_KEY driver samples the front light sensor in its own
 * timer. Its request 0 is a signed distance from its cached level (1).
 * A distance of -1 is valid. The two factory curves both have even targets.
 * The display wrapper can report success when the LCD skipped the write.
 * Reconcile with hardware, allowing one step of PWM readback rounding. */
static void ambient(Window*w){
    int (*light)(int,int)=(int(*)(int,int))0xed58u;
    int level=w->backlight;
    // Subcommand 6 resizes AND clears the averaging window. Do this once.
    if(level==-1){
        if(light(6,8)!=0)return;
        w->backlight=-2; // configured, even if the LCD is not yet available
    }
    int actual=(*(int(*volatile*)(void))0xe1f0005cu)();
    if((unsigned)actual>15)return;
    if(level<0||level-actual>1||actual-level>1)level=actual;
    w->backlight=level;
    int cached=light(1,0);
    if((unsigned)cached>15)return;
    int delta=light(0,0);
    if(delta < -15 || delta > 10)return;
    int target=cached+delta;
    if((unsigned)target>10 || (target&1))return;
    // Use the brighter factory endpoint only in the brightest sensor bin.
    if(target==2&&light(2,0)==1)target=0;
    if(w->pending_light!=target){w->pending_light=target;return;}
    // At rest reassert a one-code mismatch only once per status interval.
    // This also retries a dropped final step without chasing PWM rounding.
    if(level!=target||(actual!=level&&w->poll_ticks==0)){
        level+=(level<target)-(level>target);
        if((*(int(*volatile*)(int))0xe1f00058u)(level)!=0)return;
    }
    w->backlight=level;
    if(level!=cached)light(4,level);
}
static int receive_old(const u8 *p,u32 n){return ((int(*)(const u8*,u32))0xc270u)(p,n);}
/* Called by the original DAP-independent UART thread. No allocation, no GUI calls. */
__attribute__((used)) int receive(const u8 *p,u32 n){
    if(n==26&&p[0]==0x55&&p[1]==0xaa&&p[2]==0x81&&p[24]==0x44&&p[25]==0xbb){
        u32 v=BOX->sequence&~1u;
        BOX->sequence=v+1;
        for(int i=0;i<26;i++)BOX->buf[i]=p[i];
        BOX->sequence=v+2;
        if((p[23]&128)&&(p[7]&128)){
            u8 compat[26];
            for(int i=0;i<26;i++)compat[i]=p[i];
            compat[7]=compat[14]=compat[15]=compat[17]=compat[18]=0;
            compat[21]=compat[22]=compat[23]=0;
            return receive_old(compat,26);
        }
    }
    return receive_old(p,n);
}
/* Stock Orange BMP blitting takes pixel coordinates and the bitmap dimensions. */
enum { FRAME_TICKS=5, STATUS_TICKS=100, POWER_TICKS=700 };
static u32 present(Window*w,const u8*bmp,unsigned x,unsigned y){
    ONE(0x114,w->attr->layer);
    ONE(0x1f0,0);
    return THREE(0x240,bmp,x,y);
}
static void render(Window*w,int full){
    if(!w||!w->attr||!w->attr->layer)return;
    Screen*s=&w->screen;
    if(w->shutdown){
        draw_power(s,1,256);
    }else if(full)draw(s);
    else{
        if(w->partial){
            const u8 *strip=draw_strip(s);
            if(present(w,strip,STRIP_X,STRIP_Y)==0)return;
            w->partial=0;
        }
        draw_motion(s);
    }
    present(w,s->bmp,0,0);
}
static void load_art(Window*w){
    void *f=((void*(*)(const char*,const char*))0x20bd0u)("d:\\res\\boot_ui\\airmeter.dat","rb");
    if(!f)return;
    void (*seek)(void*,int,int)=(void(*)(void*,int,int))0x20c18u;
    unsigned (*tell)(void*)=(unsigned(*)(void*))0x20c24u;
    /* Match the factory file reader: tell returns the current file offset. */
    seek(f,0,2);
    unsigned n=tell(f);
    seek(f,0,0);
    if(n>=4u*W*H&&n<=0x190000&&tell(f)==0){
        u8*p=alloc(n);
        if(p){
            unsigned got=((unsigned(*)(void*,unsigned,unsigned,void*))0x20bf4u)(p,1,n,f);
            if(got==n&&artwork_valid(p,n)){
                w->art=p;w->art_size=n;
                artwork_attach(&w->screen,p);
            }else release(p,n);
        }
    }
    ((void(*)(void*))0x20bdcu)(f);
}
/* Original power_on_scene_win keeps its timer, UART and parent notification.
 * Append one pointer to the 0x7c-byte control, leaving its icon handles intact. */
typedef struct {
    Attr *attr;
    u32 icons[13], left, rest[16];
    Window *frame;
} Boot;
_Static_assert(__builtin_offsetof(Boot,left)==0x38 && sizeof(Boot)==0x80,"power window layout");
__attribute__((used)) int boot_frame(u32 win){
    Boot*b=(Boot*)ONE(0x70,win);
    if(!b||!b->attr||!b->attr->layer)return -1;
    Window*w=b->frame;
    if(!w){
        w=alloc(sizeof(Window));
        if(!w)return -1;
        b->frame=w;w->attr=b->attr;w->art=0;
        init(&w->screen);
        load_art(w);
    }
    draw_countdown(&w->screen,b->left);
    return present(w,w->screen.bmp,0,0);
}
__attribute__((used)) void boot_release(u32 win){
    Boot*b=(Boot*)ONE(0x70,win);
    if(b&&b->frame){
        Window*w=b->frame;
        if(w->art)release(w->art,w->art_size);
        release(w,sizeof(Window));
        b->frame=0;
    }
    ((void(*)(u32))0xa684u)(win);
}
static void tick(Window*w){
    Screen*s=&w->screen;
    u32 oldcount=s->count;
    u32 seq=BOX->sequence;
    u8 p[26];for(int i=0;i<26;i++)p[i]=BOX->buf[i];
    Sample q;
    if(!(seq&1)&&seq!=w->seq&&seq==BOX->sequence&&decode(&q,p,26,&s->wifi,&s->fullclock)){
        w->seq=seq;
        s->stale=0;
        s->battery=p[20]>>5;
        // A pre-existing connection is not proof of a new association.
        if(s->popup==3&&!s->pair){
            if(s->wifi==3||s->wifi==4)s->listening=1;
            if(s->listening&&(s->wifi==1||s->wifi==2||s->wifi==5||s->wifi==6))s->popup=1;
        }
        s->clock=q.clock;s->clock_valid=1;
        if(s->fullclock&&s->count){
            Sample prev=s->ring[s->count%CAP];
            // Fill brief missed intervals. A large clock correction starts a new segment.
            if(prev.clock>=631152000u && q.clock!=prev.clock+1){
                if(q.clock==prev.clock){replace_latest(s,q);goto request;}
                unsigned missing=q.clock-prev.clock-1;
                if(missing>60)missing=1;
                prev.v[0]=prev.v[1]=prev.v[2]=prev.fine=prev.coarse=MISS;
                while(missing--){prev.clock++;add(s,prev);}
            }
        }
        add(s,q);
    }else{
        s->stale=1;
        if(s->count){
            q=s->ring[s->count%CAP];q.clock++;
            q.v[0]=q.v[1]=q.v[2]=q.fine=q.coarse=MISS;
            add(s,q);
        }
    }
request:
    if(!s->stale && s->count!=oldcount && (oldcount==0||s->count/30!=oldcount/30))
        w->activity=1;
    poll();

}
__attribute__((used)) int scene(Msg*m){
    u32 win=m->win;
    if(m->msg==0){
        Attr *attr=(Attr *)ONE(0x68,win);
        if(!attr||!attr->layer)return -1;
        Window*w=alloc(sizeof(Window));
        if(!w)return -1;
        w->attr=attr;w->seq=BOX->sequence;init(&w->screen);
        w->art=0;w->art_size=0;
        w->shutdown=0;w->poll_ticks=0;
        w->partial=1;w->dirty=0;w->backlight=w->pending_light=-1;w->activity=0;
        w->screen.clock_fixed=1;
        load_art(w);
        TWO(0x74,win,w);
        TWO(0x10c,attr->layer,0);
        ONE(0x13c,attr->layer);
        ((void(*)(u32,u32))0xeb50u)(win,FRAME_TICKS);
        poll();render(w,1);return 0;
    }
    Window*w=(Window*)ONE(0x70,win);
    if(!w)return 0;
    Screen*s=&w->screen;
    switch(m->msg){
    case 1:
        ((void(*)(u32))0xebbcu)(win);
        TWO(0x74,win,0);
        if(w->art)release(w->art,w->art_size);
        if(w->attr)release(w->attr,sizeof(Attr));
        release(w,sizeof(Window));return 0;
    case 2:render(w,1);return 0;
    case 6:{
        if(w->shutdown)return 0;
        int x=(short)m->arg,y=(short)(m->arg>>16);
        switch(m->key){
        case 0x80:case 0x8d:
            if(ONE(0xac,0)!=win)ONE(0xa8,win);
            gesture(s,0,x,y);break;
        case 0x82:
            if(x!=s->lastx){gesture(s,1,x,y);s->lastx=x;if(s->dragging==2)w->dirty=1;}break;
        case 0x81:case 0x89:
            gesture(s,2,x,y);w->dirty=0;render(w,1);break;
        }
        return 0;
    }
    case 0x13:
        if(m->key==0x13){
            if(w->shutdown){
                // The STM32 normally cuts power after five slow ticks. If
                // it stays on, resume sampling without requiring another event.
                w->shutdown-=FRAME_TICKS;
                if(w->shutdown)return 0;
                w->poll_ticks=0;poll();render(w,1);
                return 0;
            }
            w->poll_ticks+=FRAME_TICKS;
            // The stock UART worker has one shared post-send read flag.
            // Send control traffic halfway between status polls.
            if(w->poll_ticks==STATUS_TICKS/2){
                if(s->pair){command(5,1,0);s->pair=0;s->listening=0;}
                else if(w->activity){command(2,1,15);w->activity=0;}
            }
            int sampled=w->poll_ticks>=STATUS_TICKS;
            if(sampled){w->poll_ticks-=STATUS_TICKS;tick(w);}
            if(w->poll_ticks%(STATUS_TICKS/4)==0)ambient(w);
            advance_motion(s,FRAME_TICKS);
            int full=sampled||w->dirty;
            w->dirty=0;
            if(full||(s->count&&!s->dragging&&!s->popup))render(w,full);
        }
        return 0;
    case 0x2130:
        // 87/2 and 87/3 are reversible display mode changes, including
        // automatic ones. Acknowledge both without suspending the dashboard.
        if(m->key<=1)command(2,1,0x14+m->key);
        return 0;
    case 0x2112:
        // 87/1 is the power-off request (stock scene at 0x121b8).
        if(!w->shutdown){
            w->shutdown=POWER_TICKS;
            render(w,1);
            command(2,1,0x13);
        }
        return 0;
    default:return ONE(0x5a4,m);
    }
}
