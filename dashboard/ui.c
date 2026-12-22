#include "ui.h"
struct glyph {u16 off; signed char dx,dy; u8 w,h,advance;};
#include "font.h"
static const char alphabet[]=" ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-+:.%/\1\2\3()";
static const int spans[]={60,900,3600,21600,86400};
static const char *const labels[]={"1 min","15 min","1 h","6 h","24 h","Auto"};
static int absdiff(int a,int b){return a>b?a-b:b-a;}
static int min(int a,int b){return a<b?a:b;}
static int max(int a,int b){return a>b?a:b;}
static int clamp(int x,int a,int b){return max(a,min(b,x));}
static void put32(u8 *p,u32 x){for(int i=0;i<4;i++){p[i]=x;x>>=8;}}
static void bmp_header(u8*b,int w,int h){
    unsigned len=w*h*3;
    b[0]='B'; b[1]='M'; put32(b+2,HEADER+len);put32(b+10,HEADER);
    put32(b+14,40);put32(b+18,w);put32(b+22,h);b[26]=1;b[28]=24;put32(b+34,len);
}
void init(Screen *s){
    for(unsigned i=0;i<sizeof(*s);i++)((u8*)s)[i]=0;
    s->range_choice=AUTO_RANGE;
    s->window=1;
    bmp_header(s->bmp,W,H);
    bmp_header(s->strip,STRIP_W,STRIP_H);
}
static int md(int year,int m){
    static const int days[]={31,28,31,30,31,30,31,31,30,31,30,31};
    return days[m-1]+(m==2 && !(year%4));
}
u32 stamp(int y,int m,int d,int h,int minute,int sec){
    if(y<2000||y>2099||m<1||m>12||d<1||d>md(y,m)||h<0||h>23||minute<0||minute>59||sec<0||sec>59)return 0;
    u32 days=(y-2000)*365+(y-1997)/4+d-1;
    for(int j=1;j<m;j++)days+=md(y,j);
    return days*86400u+h*3600+minute*60+sec;
}
int decode(Sample *q,const u8 *b,int n,int *radio,int *dated){
    if(n!=26||b[0]!=0x55||b[1]!=0xaa||b[2]!=0x81||b[24]!=0x44||b[25]!=0xbb)return 0;
    q->flags=0;
    int hh=b[20]&31,mm=b[19]&63;
    int ext=(b[23]&128)&&(b[7]&128);
    q->clock=ext?stamp(2000+(b[23]&127),b[22]&127,b[21]&127,hh,mm,b[7]&63):0;
    if(hh>23||mm>59||(ext&&(b[23]&127)>=20&&!q->clock))return 0;
    *dated=q->clock>=631152000u; // ignore default dates before 2020
    if(!*dated)q->clock=hh*3600+mm*60;
    *radio=b[16]>>4;
    q->v[CO2]=((b[3]&31)<<8)+b[4];
    q->v[GAS]=((b[5]&63)<<8)+b[6];
    q->v[PM]=b[8]*256+b[9];
    q->fine=ext?b[14]*256+b[15]:MISS;
    q->coarse=ext?b[17]*256+b[18]:MISS;
    if(q->v[CO2]<400||q->v[CO2]>=5000)q->v[CO2]=MISS;
    if(ext){
        if(b[7]&64) q->v[CO2]=MISS;
        if(b[21]&128) q->v[PM]=q->fine=q->coarse=MISS;
        if(b[22]&128) q->v[GAS]=MISS;
    }
    return 1;
}
// One slot per second. Never look beyond the selected
// instant, across a missing reading, or into overwritten history.
enum { LONGEST=20 };
static int plot_value(const Screen*s,unsigned n,int row){
    static const int periods[]={LONGEST,10,5};
    int j=n%CAP,sum=0,k=0;
    int limit=min(periods[row],n-s->first+1);
    for(;k<limit;k++){
        int v=s->ring[j].v[row];
        if(v==MISS)break;
        sum+=v;
        if(s->ring[j].flags==AFTER_GAP){k++;break;}
        if(--j<0)j=CAP-1;
    }
    return k?(sum*PLOT_SCALE+k/2)/k:-1;
}
static void empty(Bucket*b){
    b->low=0x7fffffff;b->first=b->last=-1;b->high=b->raw_peak=b->gap=0;
}
static void observe(Bucket*b,const Screen*s,unsigned n,int row){
    int v=plot_value(s,n,row);
    if(v<0){b->gap=1;return;}
    int raw=s->ring[n%CAP].v[row];
    if(s->ring[n%CAP].flags==AFTER_GAP)b->gap=1;
    if(s->ring[n%CAP].flags!=HELD&&raw>b->raw_peak){b->raw_peak=raw;b->peak_at=n;}
    if(b->first<0)b->first=v;
    b->last=v;b->high=max(v,b->high);b->low=min(v,b->low);
}
static Bucket* batch(Screen*s,unsigned n){
    return s->batches[(n/SAMPLE_BATCH)%SAMPLE_BATCHES];
}
static void add_batch(Screen*s,unsigned n){
    Bucket*b=batch(s,n);
    for(int row=0;row<3;row++){
        if(n==1||n%SAMPLE_BATCH==0)empty(&b[row]);
        observe(&b[row],s,n,row);
    }
}
void replace_latest(Screen*s,Sample q){
    if(!s->count)return;
    unsigned n=s->count,start=n;
    // At a faster cadence we can reach estimated second 59 before the
    // real minute ends. Reclaim a held slot instead of dropping a poll.
    if(s->clock_fixed&&!s->fullclock&&s->polls<=60){
        while(start>s->first&&s->ring[start%CAP].clock>s->minute&&s->ring[start%CAP].flags!=HELD)
            start--;
        // Preserve the selected observation when its slot moves.
        if(s->cursor>start&&s->cursor<=n)s->cursor--;
        for(unsigned i=start;i<n;i++){
            Sample v=s->ring[(i+1)%CAP];
            v.clock--;
            s->ring[i%CAP]=v;
        }
    }
    if(start==n&&s->ring[n%CAP].flags==AFTER_GAP)q.flags=AFTER_GAP;
    s->ring[n%CAP]=q;
    for(unsigned i=max(1,start-start%SAMPLE_BATCH);i<=n;i++)add_batch(s,i);
}
static void append(Screen*s,Sample q){
    unsigned n=++s->count;
    s->ring[n%CAP]=q;
    s->first=max(s->first,n>CAP?n-CAP+1:1);
    add_batch(s,n);
    if(!s->history)s->end=n;
    else if(s->end<s->first+spans[s->window] && n>CAP)
        s->end=s->first+spans[s->window];
    if(s->cursor<s->first)s->cursor=0;
}
// All gestures and scales use seconds. Hold the last observed value between
// polls for a time-weighted average. Held slots do not count as extra peaks.
void add(Screen*s,Sample q){
    q.flags=0;
    if(!s->clock_fixed){s->clock=q.clock;s->clock_valid=1;}
    if(s->clock_fixed&&s->count){
        // A missing reply advances only the visible axis. Do not evict real
        // samples or overwrite batches until a reply confirms the gap.
        if(s->stale){
            if(!s->missed)s->anchor=s->count;
            if(!s->fullclock)s->polls++;
            s->count=s->anchor+(++s->missed)*60/s->rate;
            goto reconcile;
        }
        unsigned provisional=s->missed?s->count-s->anchor:0;
        s->count-=provisional;
        Sample prev=s->ring[s->count%CAP];
        unsigned elapsed=q.clock-prev.clock,limit=61+s->missed*6;
        // A dated clock may repeat once. HH:MM lasts up to sixty polls.
        if(q.clock==s->minute&&(s->fullclock?(s->polls>=2||s->missed>2):s->polls>=60)){
            unsigned n=s->polls=max(60,s->polls);
            s->polls++;
            elapsed=provisional+(n+1)*60/s->rate-n*60/s->rate;
            q.clock=prev.clock+elapsed;
            if(!s->fullclock)q.clock%=86400;
        }else if(s->fullclock){
            // On recovery, collapse the provisional tail into the last
            // confirmed second. The newest observation wins for that second.
            unsigned back=prev.clock-s->minute;
            if(back&&back<=s->count-s->first){
                while(back--){
                    if(s->ring[s->count%CAP].flags==AFTER_GAP)prev.flags=AFTER_GAP;
                    s->count--;
                }
                prev.clock=s->minute;
                replace_latest(s,prev);
                elapsed=q.clock-prev.clock;
            }
            s->polls=q.clock==s->minute?2:1;
            s->minute=q.clock;
        }else{
            if(q.clock!=s->minute){
                int next=(s->minute+60)%86400==q.clock;
                elapsed=(q.clock+86400-prev.clock)%86400;
                if(next&&!s->aligned&&s->count<=60){
                    // The first HH:MM had no seconds. Account for missed
                    // polls before anchoring it to the observed boundary.
                    unsigned gap=s->missed?(s->missed+1)*60/s->rate:1;
                    if(elapsed>gap){
                        for(unsigned i=1;i<=s->count;i++)s->ring[i].clock+=elapsed-gap;
                        prev.clock+=elapsed-gap;
                        elapsed=gap;
                    }
                }
                if((!next&&!s->missed)||s->polls-s->missed>60)elapsed=CAP;
                if(next&&s->aligned==1&&s->missed<=2&&s->polls>=10&&s->polls<=60)
                    s->rate=s->polls;
                s->aligned=1;s->polls=s->offset=0;s->minute=q.clock;
                // HH:MM alone cannot locate a reply after a full day.
                if(provisional>=CAP-1)elapsed=CAP;
                else if(s->missed>2){
                    // The first reply can be well inside a new minute.
                    // Clamp both ends to the observed minute. A late estimate
                    // must not turn a gap into a full minute of held data.
                    // Estimated seconds do not count as observed polls.
                    unsigned estimate=(s->missed+1)*60/s->rate;
                    s->offset=estimate>elapsed?min(59,estimate-elapsed):0;
                    elapsed+=s->offset;q.clock+=s->offset;
                    s->aligned=2;
                }
            }else{
                unsigned offset=min(59,s->offset+s->polls*60/s->rate);
                q.clock=s->minute+offset;
                elapsed=q.clock-prev.clock;
            }
            s->polls++;
        }
        int gap=s->missed;
        s->missed=0;
        // A later poll can reclaim the last held slot at :59. The first
        // real reading must retain its own break even if that slot is gone.
        if(gap)q.flags=AFTER_GAP;
        if(!elapsed){
            if(gap){
                Sample missing=prev;
                missing.flags=0;
                missing.v[0]=missing.v[1]=missing.v[2]=missing.fine=missing.coarse=MISS;
                replace_latest(s,missing);
            }
            replace_latest(s,q);
            goto reconcile;
        }
        if(elapsed>limit||elapsed>=CAP){
            // A discontinuous clock (e.g. DST) cannot share the same
            // seconds axis. Start a new segment at the corrected time.
            s->first=s->count=s->cursor=s->history=s->dragging=s->aligned=0;
        }else{
            if(gap||(s->fullclock&&elapsed>6))
                prev.v[0]=prev.v[1]=prev.v[2]=prev.fine=prev.coarse=MISS;
            prev.flags=HELD;
            while(--elapsed){if(++prev.clock==86400)prev.clock=0;append(s,prev);}
        }
    }else if(s->clock_fixed){
        s->rate=25;s->minute=q.clock;s->polls=1;s->offset=0;
    }
    append(s,q);
reconcile:
    if(!s->history||s->end>s->count)s->end=s->count;
    if(s->cursor>s->end)s->cursor=0;
}
static inline u8* pos(Screen*s,int x,int y){
    if(s->clipped)return s->strip+HEADER+3*((STRIP_Y+STRIP_H-1-y)*STRIP_W+x-STRIP_X);
    return s->bmp+HEADER+3*((H-1-y)*W+x);
}
static inline void paint(u8*p,u32 c){p[0]=c;p[1]=c>>8;p[2]=c>>16;}
typedef u32 pixel_word __attribute__((may_alias));
static inline void fill_pixels(u8*p,unsigned n,u32 c){
    // Four 24-bit pixels form three aligned 32-bit words.
    while(n&&((__UINTPTR_TYPE__)p&3u)){paint(p,c);p+=3;n--;}
    const u32 a=c|(c<<24),b=(c>>8)|(c<<16),d=(c>>16)|(c<<8);
    while(n>=4){
        pixel_word *words=(pixel_word*)p;
        words[0]=a;words[1]=b;words[2]=d;
        p+=12;n-=4;
    }
    while(n--){paint(p,c);p+=3;}
}
static void rect(Screen*s,int x,int y,int w,int h,u32 c){
    int x1=min(W,x+w),y1=min(H,y+h);
    if(s->clipped){x=max(STRIP_X,x);y=max(STRIP_Y,y);y1=min(STRIP_Y+STRIP_H,y1);}
    else{x=max(0,x);y=max(0,y);}
    if(x>=x1)return;
    for(int j=y;j<y1;j++)fill_pixels(pos(s,x,j),x1-x,c);
}
static u32 mix(u32 a,u32 b,unsigned n){
    u32 rb=((a&0xff00ff)*(256-n)+(b&0xff00ff)*n)&0xff00ff00;
    u32 green=((a&0x00ff00)*(256-n)+(b&0x00ff00)*n)&0x00ff0000;
    return (rb|green)>>8;
}
static void disk(Screen*s,int x,int y,int r,u32 c){
    for(int i=-r;i<=r;i++){
        int dx=r;while(dx*dx+i*i>r*r)dx--;
        rect(s,x-dx,y+i,2*dx+1,1,c);
    }
}
static void pill(Screen*s,int x,int y,int w,int h,u32 c){
    rect(s,x+7,y,w-14,h,c);rect(s,x,y+7,w,h-14,c);
    for(int i=0;i<4;i++)disk(s,x+(i&1?w-8:7),y+(i&2?h-8:7),7,c);
}
static const struct glyph* glyph(const Screen*s,int font,char c){
    int i=0;
    while(alphabet[i]&&alphabet[i]!=c)i++;
    if(!alphabet[i])i=0;
    if(!s->font)return &fallback_glyphs[i];
    const struct glyph *glyphs=(const struct glyph*)s->font;
    return glyphs+(font==3?148:74*font)+i;
}
static int width(const Screen*s,int f,const char*t){
    int n=0;
    while(*t)n+=glyph(s,f,*t++)->advance;
    return n;
}
static int text(Screen*s,int x,int y,int f,u32 color,const char*t){
    const u8 *bits=s->font?s->font+FONT_GLYPHS*sizeof(struct glyph):fallback_bits;
    while(*t){
        const struct glyph*g=glyph(s,f,*t++);
        for(int j=0;j<g->h;j++)for(int i=0;i<g->w;i++){
            int p=j*g->w+i;
            int a=s->font?(bits[g->off+(p>>2)]>>((p&3)*2))&3:
                3*((bits[g->off+(p>>3)]>>(p&7))&1);
            int xx=x+i+g->dx,yy=y+j+g->dy;
            if(a&&(unsigned)xx<W&&(unsigned)yy<H&&(!s->clipped||(xx>=STRIP_X&&yy>=STRIP_Y&&yy<STRIP_Y+STRIP_H))){
                u8*dst=pos(s,xx,yy);
                paint(dst,a==3?color:mix(dst[0]+(dst[1]<<8)+(dst[2]<<16),color,a*85));
            }
        }
        x+=g->advance;
    }
    return x;
}
#define FONT_TOTAL (FONT_GLYPHS*sizeof(struct glyph)+((FONT_BYTES+1)&~1u))
#define MURAL_BYTES (TILE_COLUMNS*MURAL_ROWS*2)
static u32 get32(const u8*p){return (u32)p[0]|((u32)p[1]<<8)|((u32)p[2]<<16)|((u32)p[3]<<24);}
int artwork_valid(const u8*data,unsigned size){
    if(size!=20+FONT_TOTAL+4u*W*H+MURAL_BYTES)return 0;
    static const char magic[]="LAM01V2";
    for(unsigned i=0;i<sizeof magic;i++)if(data[i]!=(u8)magic[i])return 0;
    if(get32(data+8)!=FONT_TOTAL||get32(data+12)!=2u*W*H||get32(data+16)!=MURAL_BYTES)return 0;
    const struct glyph*glyphs=(const struct glyph*)(data+20);
    for(unsigned i=0;i<FONT_GLYPHS;i++){
        const struct glyph*g=&glyphs[i];
        if(g->off+(g->w*g->h+3u)/4u>FONT_BYTES)return 0;
    }
    return 1;
}
void artwork_attach(Screen*s,const u8*data){
    s->font=data+20;
    s->splash=(const u16*)(s->font+FONT_TOTAL);
    s->mural=s->splash+2u*W*H;
}
static inline u32 expand565(unsigned v){
    unsigned r=v>>11,g=(v>>5)&63,b=v&31;
    return (((r<<3)|(r>>2))<<16)
        | (((g<<2)|(g>>4))<<8)
        | (b<<3)|(b>>2);
}
void draw_power(Screen*s,int off,unsigned brightness){
    if(s->splash){
        const u16*p=s->splash+(off?W*H:0);
        for(int y=0;y<H;y++){
            u8*dst=pos(s,0,y);
            for(int x=0;x<W;x++,dst+=3){
                paint(dst,mix(0,expand565(*p++),brightness));
            }
        }
    }else{
        rect(s,0,0,W,H,0x0b141f);
        const char*title="air meter v1";
        text(s,(W-width(s,1,title))/2,427,1,0x86f5cf,title);
    }
}
static void center(Screen*s,int x,int y,int f,u32 c,const char*t){text(s,x-width(s,f,t)/2,y,f,c,t);}
static void right(Screen*s,int x,int y,u32 c,const char*t){text(s,x-width(s,0,t),y,0,c,t);}
static char* num(char*p,unsigned v,int digits){
    if(v>=10||digits>1)p=num(p,v/10,digits-1);
    *p++='0'+v%10;*p=0;return p;
}
void draw_countdown(Screen*s,unsigned remaining){
    const u32 mint=0x86f5cf;
    if(remaining>5)remaining=5;
    draw_power(s,0,256);
    /* Five seconds on the same cadence as the stock window. */
    for(unsigned i=0;i<5;i++)
        rect(s,245+54*i,458,49,5,i<5-remaining?mint:0x536179);
    char t[5];
    char*p=num(t,remaining,2);
    *p++='s';*p=0;
    text(s,527,466,0,mint,t);
}
static void value(char*p,int chan,int v){
    if(v==MISS){p[0]=p[1]='-';p[2]=0;}
    else if(chan==GAS){p=num(p,v/100,1);*p++='.';num(p,v%100,2);}
    else num(p,v,1);
}
static void hm(char*p,u32 t,int seconds){
    p=num(p,t==86400?24:t/3600%24,2);*p++=':';p=num(p,t/60%60,2);
    if(seconds){*p++=':';num(p,t%60,2);}
}
#define X 54
#define P 431
#define TOP 47
#define ROW 144
#define HEIGHT 138
#define RIGHT 794

/* The four entries in each palette follow Good, Medium, Bad and Missing. */
static const u32 line_colors[]={0x69f7b7,0xffdc79,0xff586d,0x9393bc};
static const u32 digits[]={0x84ffc4,0xffe096,0xff7c82,0xa6a6cd};
static const u32 panel_colors[]={0x0c3941,0x3c304a,0x441b35,0x211c42};
static const u32 borders[]={0x246870,0x73566d,0x9b3c58,0x42436c};
static const int lower[]={5,800,5}, upper[]={15,1500,10};
static const int bottom[]={0,400,0}, motion_max[]={55,1600,15};
static const char *const names[]={"PM2.5","CO\3","HCHO"};
static const char *const units[]={"(\1g/m\2)","(ppm)","(mg/m\2)"};
static const char *const grades[]={"GOOD","MEDIUM","BAD",""};
#define CONSOLE_BG 0x080721
#define PLOT_BG 0x111037
#define CONSOLE_INK 0xefecff
#define CONSOLE_MUTED 0xb6b9ed
#define CONSOLE_ACCENT 0x9183ff

static int plot_grade(int row,int v){
    if(v<=lower[row]*PLOT_SCALE)return 0;
    return v>upper[row]*PLOT_SCALE-(row==CO2)?2:1;
}
static int grade(int sensor,int value){
    return value==MISS?3:plot_grade(sensor,value*PLOT_SCALE);
}
static int strength(int sensor,int value){
    if(value==MISS)return 0;
    int a=bottom[sensor],b=upper[sensor],c=sensor==CO2?2500:motion_max[sensor];
    return clamp(value<=b?20+(value-a)*148/(b-a):168+(value-b)*88/(c-b),20,256);
}
static int wave(unsigned p){return sine_lut[p&255u];}
static int ridge(int wavefront,int softness){
    return max(0,127-absdiff(wavefront,0)*softness);
}
static u32 hash(unsigned x){
    x^=x>>16;
    x*=0x7feb352du;
    x^=x>>15;
    return x;
}
static const Sample *selected(const Screen*s){
    unsigned n=s->cursor?s->cursor:s->end;
    if(!n||(s->missed&&n>s->anchor))return 0;
    return &s->ring[n%CAP];
}
static u32 surface(int x,int level){
    return mix(PLOT_BG,panel_colors[level],clamp((x-381)*256/237,0,256));
}
static void panel_left(Screen*s,int y,int level){
    const u32 edge=borders[level];
    rect(s,7,y+3,STRIP_X-7,HEIGHT-6,PLOT_BG);
    rect(s,13,y,STRIP_X-13,3,PLOT_BG);
    rect(s,13,y+HEIGHT-3,STRIP_X-13,3,PLOT_BG);
    for(int x=382;x<STRIP_X;x++)rect(s,x,y,1,HEIGHT,surface(x,level));
    rect(s,7,y+3,1,HEIGHT-6,edge);
    rect(s,8,y+3,5,1,edge);rect(s,8,y+HEIGHT-4,5,1,edge);
    rect(s,13,y,STRIP_X-13,1,edge);
    rect(s,13,y+HEIGHT-1,STRIP_X-13,1,edge);
}
static void prepare_tiles(Screen*s,int row,int level){
    if(s->art_grade[row]==level+1)return;
    for(int x=0;x<TILE_COLUMNS;x++){
        u32 base=surface(STRIP_X+x*TILE,level);
        unsigned fade=min(row==PM?78:row==CO2?120:53,x*3);
        for(int y=0;y<HEIGHT/TILE;y++){
            u32 rgb=base;
            if(s->mural){
                unsigned tex=s->mural[(y+row*(ROW/TILE))*TILE_COLUMNS+x];
                rgb=mix(base,expand565(tex),fade);
            }else if(row==PM){
                // A small pixel planet even if the artwork file is unavailable.
                int dx=x-48,dy=y-20,r2=dx*dx+dy*dy;
                if(r2<=24*24&&!(y==15&&x<37)&&!(y==22&&x>48))
                    rgb=mix(base,0x76ffc4,r2<=22*22?fade:fade/2);
            }else if(row==CO2){
                // Layered ridges behind the moving mesh.
                int crest=27+wave(5*x)/16+wave(13*x)/32;
                int front=40-absdiff(x,50)/4+wave(8*x)/24;
                if(y>=crest-1)rgb=mix(base,y==crest-1?0x9183ff:0x4933ac,fade);
                if(y>=front)rgb=mix(base,y==front?0x7091fc:0x080721,fade);
            }
            s->tiles[row][y][x]=rgb;
        }
    }
    s->art_grade[row]=level+1;
}
static int field(int row,unsigned x,unsigned y,unsigned phase,int power){
    if(row==CO2){
        // A warped lattice. Shorter wavelengths tighten the net without
        // extra tiles or extra passes on the ARM9.
        int u=((int)x-150)*(104+power)/40, v=((int)y-69)*(104+power)/40;
        int w=wave(2*x+phase)/3+wave(4*y-phase)/4;
        int a=wave(u+v+w+phase);
        int b=wave(u-v+w-phase);
        return max(ridge(a,2),ridge(b,2));
    }
    int drift=wave(x+y-phase)+wave(3*y+phase);
    int curl=wave(2*x+2*y+phase+drift/3)+wave(3*y-2*x-phase);
    int fold=max(0,wave(curl/2+2*y+phase+wave(x+phase)/3));
    int haze=48+(wave(2*x+y+phase)+127)/5;
    return haze+fold*fold/220+ridge(curl,3)/5;
}
static inline void paint_tile(u8*p,int stride,u32 rgb){
    for(int y=0;y<TILE;y++,p-=stride){
        paint(p,rgb);paint(p+3,rgb);paint(p+6,rgb);
    }
}
static void backdrop(Screen*s,int row,int y,int level){
    prepare_tiles(s,row,level);
    const u32 edge=borders[level],hue=line_colors[level];
    const unsigned phase=s->motion[row]>>4;
    const int power=s->intensity[row],stride=(s->clipped?STRIP_W:W)*3;
    for(int ty=0;ty<HEIGHT/TILE;ty++){
        u8*p=pos(s,STRIP_X,y+ty*TILE);
        const int corner=ty==0||ty==HEIGHT/TILE-1;
        const int end=corner?96:98;
        const int gain=row==CO2?107+power/4:67+power/4;
        for(int tx=0;tx<end;tx++,p+=TILE*3){
            u32 rgb=s->tiles[row][ty][tx];
            if(row!=PM&&level!=3){
                int envelope=clamp((tx-2)*6,0,256);
                int a=(field(row,(unsigned)tx*TILE,(unsigned)ty*TILE,phase,power)*gain*envelope)>>15;
                if(row==CO2&&ty<39&&ty>=4)
                    a=a*clamp(tx-37,12,32)/32;
                rgb=mix(rgb,hue,a);
            }
            paint_tile(p,stride,rgb);
        }
        rect(s,STRIP_X+end*TILE,y+ty*TILE,(TILE_COLUMNS-end)*TILE,TILE,CONSOLE_BG);
        rect(s,STRIP_X+end*TILE-1,y+ty*TILE,1,TILE,edge);
    }
    rect(s,STRIP_X,y,288,1,edge);
    rect(s,STRIP_X,y+HEIGHT-1,288,1,edge);
    rect(s,788,y+3,6,1,edge);
    rect(s,788,y+HEIGHT-4,6,1,edge);
    if(row!=PM||level==3)return;
    // Stable seeds keep existing flecks moving as new ones appear.
    // 5, 15 and 50 ug/m3 target 60, 256 and 872 flecks respectively.
    int count=power<=168?21+power*power/120:256+(power-168)*8;
    for(int i=0;i<count;i++){
        u32 a=hash(i+301),b=hash(i+1701);
        unsigned p=((a&255u)+((s->motion[PM]*(3+(b&7u)))>>6))&255u;
        int x=519+((a>>8)%302)-(int)(p>>3)+wave((b>>12)+phase)/11;
        int dy=p*162/256-14+wave((a>>24)+phase)/18;
        if(x<STRIP_X+7||x>785||dy<4||dy>132)continue;
        int size=2+((b>>5)&1)+((b&15)==0);
        int alpha=(90+((a>>20)&127))*min(x-STRIP_X,74)/74;
        if(dy>=12&&dy<=115&&x<702)alpha=alpha*2/3;
        u32 base=s->tiles[PM][dy/TILE][(x-STRIP_X)/TILE];
        rect(s,x,y+dy,size,size,mix(base,digits[level],alpha));
    }
}
void advance_motion(Screen*s,unsigned ticks){
    const Sample*q=selected(s);
    for(int i=0;i<3;i++){
        int desired=q?strength(i,q->v[i]):0;
        int change=desired-s->intensity[i];
        if(change)s->intensity[i]+=change>0?max(1,change/11):min(-1,change/11);
        s->motion[i]+=(unsigned)(2+s->intensity[i]/36)*ticks;
    }
}
static void dashed(Screen*s,int x,int y,int n,u32 c,int vertical){
    for(int i=0;i<n;i+=10)
        rect(s,x+(vertical?0:i),y+(vertical?i:0),vertical?1:min(4,n-i),vertical?min(4,n-i):1,c);
}
static int chart_top(int row){return TOP+row*ROW+10;}
static int chart_height(int row){return row==GAS?100:118;}
static int map_y(int n,int lo,int hi,int y,int h){
    return y+h-(clamp(n,lo,hi)-lo)*h/(hi-lo);
}
// Keep points on the correct side when two grades share a pixel.
static int trace_y(int row,int v,int floor,int ceiling,int good,int bad){
    int top=chart_top(row),y=map_y(v,floor,ceiling,top,chart_height(row));
    int band=plot_grade(row,v);
    if(!band)return y;
    if(band==2)return max(top,min(y,bad-1));
    return max(bad,min(y,good-1));
}
static void trace_column(Screen*s,int x,int a,int b,int y,int h,int good,int bad,int low,int high,int grade_at_top){
    int peak=min(a,b),trough=max(a,b);
    int first=max(y,min(low,peak-1));
    int end=min(y+h,max(high,trough+1));
    u8*p=pos(s,x,first);
    for(int j=first;j<=end;j++,p-=W*3){
        u32 color=line_colors[j==y?grade_at_top:j>=good?0:j>=bad?1:2];
        if(j>=peak-1&&j<=trough+1)paint(p,color);
        else paint(p,mix(p[0]|(p[1]<<8)|(p[2]<<16),color,113));
    }
    for(int j=end+1;j<y+h;j++,p-=W*3)
        paint(p,mix(p[0]|(p[1]<<8)|(p[2]<<16),line_colors[j>=good?0:j>=bad?1:2],(y+h-j)/4+5));
}
static void merge(Bucket*dest,const Bucket*source){
    dest->gap|=source->gap;
    if(source->first<0)return;
    if(source->raw_peak>dest->raw_peak){
        dest->raw_peak=source->raw_peak;dest->peak_at=source->peak_at;
    }
    if(dest->first<0)dest->first=source->first;
    dest->last=source->last;
    dest->low=min(dest->low,source->low);
    dest->high=max(dest->high,source->high);
}
// Nearest-rank P99 over actual samples, independent of pixel binning. Walk
// the high and low bytes separately so even a full day needs just 1 KiB.
static int pm_limit(Screen*s,int first,int end){
    int rank=0,prefix=0;
    for(int shift=8;shift>=0;shift-=8){
        for(int i=0;i<256;i++)s->bins[i]=0;
        int n=0,j=first%CAP;
        for(int i=first;i<=end;i++){
            int v=s->ring[j].flags==HELD?MISS:s->ring[j].v[PM];
            if(++j==CAP)j=0;
            if(v==MISS||(!shift&&(v>>8)!=prefix))continue;
            s->bins[(v>>shift)&255]++;
            n++;
        }
        if(!n)return 1;
        // A one-minute chart holds at most 61 samples. Let it discount
        // one outlier after 30 valid readings, but show all peaks at startup.
        if(shift)rank=n-max(n/100,n>=30);
        int k=0;
        while(rank>s->bins[k])rank-=s->bins[k++];
        prefix=prefix*256+k;
    }
    return prefix+max(1,(prefix+5)/6);
}
// All three plots use the same wall-clock boundaries, even in scrollback.
static int end_time(Screen*s){
    unsigned n=s->missed&&s->end>s->anchor?s->anchor:s->end;
    return (s->ring[n%CAP].clock+(s->end-n))%86400;
}
static void grid(Screen*s,int row,int top,int h,int span){
    static const int steps[]={15,300,600,3600,14400};
    int step=steps[s->window];
    if(!s->clock_valid||!s->count)return;
    int t=end_time(s);
    for(int ago=t%step;ago<=span;ago+=step){
        int at=(t+86400-ago)%86400,x=X+(span-ago)*P/span;
        if(at)rect(s,x,top,1,h,0x353668);
        else dashed(s,x,top,h,0x817bb8,1);
        if(row==GAS){
            char label[10];
            hm(label,at,span==60);
            int half=width(s,0,label)/2;
            center(s,min(x,498-half),465,0,at?CONSOLE_MUTED:CONSOLE_INK,label);
        }
    }
}
static void chart(Screen*s,int row){
    int top=chart_top(row),h=chart_height(row),hi=row==PM?0:motion_max[row],lo=bottom[row];
    int span=spans[s->window],en=(int)s->end,st=en-span;
    if(s->missed)en=min(en,s->anchor);
    int first=max(st,(int)s->first);
    for(int column=0;column<=P;column++){
        Bucket*b=&s->columns[column];
        empty(b);
        int i=max(first,st+(column*span+P-1)/P);
        int end=min(en+1,st+((column+1)*span+P-1)/P);
        while(i<end&&s->count){
            // Recompute the oldest window if its original prefix has expired.
            if(i%SAMPLE_BATCH==0&&i+SAMPLE_BATCH<=end&&i>=(int)s->first+LONGEST-1){
                merge(b,&batch(s,i)[row]);i+=SAMPLE_BATCH;
            }else{
                observe(b,s,i,row);i++;
            }
        }
        if(row!=PM&&b->first>=0){
            int peak=(b->high+PLOT_SCALE-1)/PLOT_SCALE;
            if(peak>=motion_max[row])peak+=max(1,peak/12);
            hi=max(hi,peak);
            lo=min(lo,b->low/PLOT_SCALE);
        }
    }
    if(row==PM)hi=s->count?pm_limit(s,first,en):1;
    const u32 ink=CONSOLE_MUTED;
    const u32 *pal=line_colors;
    int good=map_y(lower[row],lo,hi,top,h),bad=map_y(upper[row],lo,hi,top,h);
    char str[16];
    grid(s,row,top,h,span);
    rect(s,X,top+h,P+1,1,0x7373aa);
    value(str,row,lo);right(s,42,top+h+5,ink,str);
    if(row==PM){value(str,row,hi);right(s,42,top+5,ink,str);}
    if(good>=top+10&&good<=top+h-9){
        value(str,row,lower[row]);right(s,42,clamp(good,top+15,top+h-15)+5,pal[1],str);
    }
    if(bad>=top+10&&bad<=top+h-15&&good-bad>=16){
        value(str,row,upper[row]);right(s,42,row==PM?max(top+15,bad)+5:bad+5,pal[2],str);
    }
    if(lower[row]<=hi)dashed(s,X,good,P,mix(PLOT_BG,pal[1],100),0);
    if(upper[row]<=hi)dashed(s,X,bad,P,mix(PLOT_BG,pal[2],100),0);
    // The CO2 warning includes the threshold itself. Keep 1499 and 1500
    // on opposite sides even when integer scaling maps both to one pixel.
    if(row==CO2)bad++;
    int ceiling=hi*PLOT_SCALE,floor=lo*PLOT_SCALE;
    int px=0,py=0,connected=0,previous=0;
    for(int column=0;column<=P;column++){
        const Bucket*b=&s->columns[column];
        int xx=X+column;
        int peak=b->high,trough=b->low,entry=b->first,last=b->last,gap=b->gap;
        if(last<0){if(gap)connected=0;continue;}
        // A wide column can contain disjoint runs. Mark its extremes
        // separately so no line or area fill bridges the missing period.
        if(gap){
            rect(s,xx,trace_y(row,peak,floor,ceiling,good,bad),1,1,pal[plot_grade(row,peak)]);
            rect(s,xx,trace_y(row,trough,floor,ceiling,good,bad),1,1,pal[plot_grade(row,trough)]);
            connected=0;
            continue;
        }
        int start_y=trace_y(row,entry,floor,ceiling,good,bad);
        if(connected&&xx>px){
            int yy=py;
            for(int x=px+1;x<xx;x++){
                int z=py+(start_y-py)*(x-px)/(xx-px);
                int v=previous+(entry-previous)*(x-px)/(xx-px);
                trace_column(s,x,yy,z,top,h,good,bad,yy,z,plot_grade(row,v));yy=z;
            }
            start_y=yy;
        }
        py=trace_y(row,last,floor,ceiling,good,bad);
        trace_column(s,xx,start_y,py,top,h,good,bad,map_y(peak,floor,ceiling,top,h),map_y(trough,floor,ceiling,top,h),plot_grade(row,peak));
        px=xx;previous=last;connected=1;
    }
    const Sample*q=selected(s);
    if(q&&q->v[row]!=MISS){
        int x=s->cursor?X+((int)s->cursor-st)*P/span:X+P;
        if(s->cursor)rect(s,x,top,1,h+1,ink);
        int v=plot_value(s,s->cursor?s->cursor:s->end,row);
        int y=trace_y(row,v,floor,ceiling,good,bad);
        u32 dot=pal[plot_grade(row,v)];
        rect(s,x-4,y-4,9,9,mix(PLOT_BG,dot,71));
        rect(s,x-2,y-2,5,5,dot);
    }else if(!s->count){
        center(s,X+P/2,top+h/2+7,0,ink,"Waiting for readings");
    }
    // A clipped peak can be a single sample in a column of 200 readings.
    // Keep its actual grade and the unmodified reading in the history ring.
    if(row==PM)for(int col=0;col<=P;col++){
        int peak=s->columns[col].raw_peak;
        s->markers[col]=peak>hi?s->columns[col].peak_at:0;
        if(peak>hi)for(int j=0;j<4;j++)
            rect(s,X+col-j,top-6+j,1+2*j,1,pal[grade(PM,peak)]);
    }
}
/* Six-by-nine bitmap numerals. Rectangles keep every edge on the pixel grid. */
static const u8 numeral[12][9]={
    {30,51,51,51,51,51,51,51,30},{12,28,12,12,12,12,12,12,63},
    {30,51,3,3,6,12,24,48,63},{62,3,3,6,30,3,3,3,62},
    {6,14,30,54,54,63,6,6,6},{63,48,48,62,3,3,3,51,30},
    {30,48,48,62,51,51,51,51,30},{63,3,3,6,6,12,12,24,24},
    {30,51,51,51,30,51,51,51,30},{30,51,51,51,31,3,3,51,30},
    {0,0,0,0,0,0,0,3,3},{0,0,0,0,30,0,0,0,0},
};
static int pixel_value(Screen*s,int x,int bottom,const char*str,u32 color){
    int cells=0;
    for(const char*p=str;*p;p++)cells+=*p=='.'?3:7;
    int scale=min(7,270/cells);
    int top=bottom-9*scale;
    for(const char*p=str;*p;p++){
        int id=*p=='.'?10:*p=='-'?11:*p-'0';
        int columns=id==10?2:6;
        for(int y=0;y<9;y++){
            unsigned bits=numeral[id][y];
            for(int j=0;j<columns;j++)if(bits&(1u<<(columns-1-j)))
                rect(s,x+j*scale,top+y*scale,scale,scale,color);
        }
        x+=(columns+1)*scale;
    }
    return x;
}
static void readings(Screen*s,int row,int level,const Sample*q){
    int y=TOP+ROW*row, v=q?q->v[row]:MISS;
    u32 c=digits[level],ink=CONSOLE_INK;
    char str[16];
    int end=text(s,514,y+36,3,ink,names[row]);
    text(s,end+8,y+35,0,CONSOLE_MUTED,units[row]);
    int w=width(s,0,grades[level]);
    if(w){
        rect(s,775-w-7,y+16,w+14,22,mix(panel_colors[level],line_colors[level],34));
        right(s,775,y+32,c,grades[level]);
    }
    value(str,row,v);
    end=pixel_value(s,514,y+115,str,c);
    if(row!=PM||!q||q->fine==MISS||q->coarse==MISS||end>687)return;
    int x=max(end+9,578);
    value(str,PM,q->fine);right(s,x+76,y+80,ink,str);
    value(str,PM,q->coarse);right(s,x+76,y+106,ink,str);
    text(s,x,y+80,0,CONSOLE_MUTED,"PM1");text(s,x,y+106,0,CONSOLE_MUTED,"PM10");
}
// The high nibble of byte 16 combines link progress and setup state.
// The original WT1 reports no signal strength or associated SSID here.
enum WifiState { UNKNOWN, OFFLINE, SETUP, JOINING, LOCAL, CONNECTED, TIMEOUT };
static enum WifiState wifi_state(const Screen*s){
    if(s->preview||!s->clock_valid||s->stale)return UNKNOWN;
    switch(s->wifi){
        case 0:return OFFLINE;
        case 3:return SETUP;
        case 4:return JOINING;
        case 1:case 5:return LOCAL;
        case 2:case 6:return CONNECTED;
        case 7:return TIMEOUT;
        default:return UNKNOWN;
    }
}
static const char*wifi_label(enum WifiState state){
    static const char*const names[]={"Wi-Fi --","Offline","Wi-Fi setup","Joining","Wi-Fi only","Connected","Timed out"};
    return names[state];
}
static u32 wifi_color(enum WifiState state){
    if(state==CONNECTED)return 0x69f7b7;
    if(state==OFFLINE||state==TIMEOUT)return 0xff586d;
    if(state==UNKNOWN)return CONSOLE_MUTED;
    return 0xffdc79;
}
static void battery(Screen*s){
    int n=s->battery;
    if(s->stale||!s->clock_valid||s->preview||n>5)n=-1;
    u32 c=n<0?CONSOLE_MUTED:n<=1?0xff586d:n==2?0xffdc79:0x69f7b7;
    rect(s,643,13,35,17,c);
    rect(s,678,18,3,7,c);
    rect(s,645,15,31,13,0x121231);
    if(n<0)rect(s,655,20,11,3,c);
    for(int i=0;i<n;i++)rect(s,647+6*i,17,4,9,c);
}
static void wifi_icon(Screen*s,int x,int y){
    enum WifiState state=wifi_state(s);
    u32 c=wifi_color(state);
    disk(s,x,y,2,c);
    for(int r=7;r<=13;r+=6)for(int dx=-r*3/4;dx<=r*3/4;dx++){
        int dy=r;while(dy*dy+dx*dx>r*r)dy--;
        rect(s,x+dx,y-dy-1,1,2,c);
    }
    if(state==OFFLINE)for(int i=-9;i<=9;i++)rect(s,x+i,y-8+i,2,2,0xff586d);
}
static void header(Screen*s){
    u32 bg=0x121231,ink=CONSOLE_INK;
    rect(s,0,0,W,43,bg);
    rect(s,0,42,W,1,0x514887);
    enum WifiState state=wifi_state(s);
    wifi_icon(s,28,30);text(s,48,27,0,wifi_color(state),wifi_label(state));
    battery(s);
    if(s->history){
        pill(s,165,4,142,36,0x332a60);
        center(s,236,27,0,ink,"Back to live");
    }else if(s->clock_valid&&s->count){
        int secs=end_time(s),span=spans[s->window];
        // Centre each day over its visible stretch, reserving room for Wi-Fi.
        int split=X+P*(span-min(secs,span))/span;
        if(split>=231)center(s,max(184,(X+split)/2),27,0,ink,"Yesterday");
        if(split<X+P)center(s,max((split+X+P)/2,split+30),27,0,ink,"Today");
    }
    disk(s,550,21,8,s->stale?0x3c2729:0x24433d);
    disk(s,550,21,4,s->stale?0xff7c72:0x75d7a3);
    char time[10];
    if(s->clock_valid)hm(time,s->clock%86400,0);
    else {time[0]='-';time[1]='-';time[2]=':';time[3]='-';time[4]='-';time[5]=0;}
    text(s,564,30,1,ink,time);
    rect(s,694,3,95,37,0x37316d);rect(s,695,4,93,35,0x252044);
    center(s,729,28,0,ink,labels[s->window]);
    for(int i=0;i<4;i++)rect(s,765+i,19+i,8-2*i,1,ink);
}
static void menu(Screen*s){
    u32 bg=0x1c173f,ink=CONSOLE_INK,accent=0x69f7b7;
    if(s->popup==4){
        pill(s,689,44,100,251,bg);
        for(int i=0;i<=AUTO_RANGE;i++){
            if((int)s->range_choice==i)pill(s,694,49+40*i,90,36,0x332a60);
            center(s,739,73+40*i,0,ink,labels[i]);
        }
        return;
    }
    pill(s,106,108,588,258,bg);
    enum WifiState state=wifi_state(s);
    int wait=s->popup==3;
    text(s,132,147,1,ink,s->popup==1?"Wi-Fi and clock":"Wi-Fi setup");
    right(s,664,145,wifi_color(state),s->preview?"Preview":wifi_label(state));
    rect(s,132,161,535,1,0x514887);
    if(s->popup==1){
        text(s,132,192,0,CONSOLE_MUTED,"Signal strength");
        right(s,664,192,ink,"Unavailable on this radio");
        text(s,132,224,0,CONSOLE_MUTED,"Meter clock");
        char t[10];
        if(s->clock_valid)hm(t,s->clock%86400,0);
        right(s,664,224,ink,s->clock_valid&&!s->stale?t:"--:--");
        text(s,132,266,0,CONSOLE_MUTED,"The radio remembers your Wi-Fi after setup.");
    }else if(!wait){
        text(s,132,193,0,ink,"1. Join your 2.4 GHz Wi-Fi on a Linux computer.");
        text(s,132,226,0,ink,"2. Run python3 wifi-setup.py in the project folder.");
        text(s,132,259,0,0xffdc79,"3. Tap below when prompted. This replaces saved Wi-Fi.");
    }else{
        const char*hint="Waiting for the radio to enter setup...";
        if(!s->pair){
            if(state==SETUP)hint="Send your Wi-Fi details from the computer now.";
            if(state==JOINING)hint="Joining Wi-Fi...";
            if(state==TIMEOUT)hint="Setup timed out. Close and try again.";
            if(state==UNKNOWN)hint="Waiting for a status update...";
        }
        text(s,132,208,0,ink,hint);
        text(s,132,248,0,CONSOLE_MUTED,"You can close this window and keep measuring.");
    }
    pill(s,132,293,150,48,0x332a60);center(s,207,323,0,ink,s->popup==2?"Cancel":"Close");
    if(!s->preview&&!wait){
        pill(s,337,293,330,48,0x332a60);
        center(s,502,323,0,accent,s->popup==2?"Start listening":state==CONNECTED||state==LOCAL?"Change Wi-Fi":"Set up Wi-Fi");
    }
}
static void right_panels(Screen*s){
    const Sample*q=selected(s);
    for(int row=0;row<3;row++){
        int y=TOP+row*ROW,level=grade(row,q?q->v[row]:MISS);
        backdrop(s,row,y,level);
        readings(s,row,level,q);
        if(row<2)rect(s,STRIP_X,y+HEIGHT,STRIP_W,ROW-HEIGHT,CONSOLE_BG);
    }
}
void draw(Screen*s){
    // One slot per second, including the first observation. Keep the range
    // stable under a finger, during inspection and while a gap is provisional.
    if(s->range_choice==AUTO_RANGE&&!s->history&&!s->dragging){
        unsigned count=s->missed?s->anchor:s->count;
        unsigned i=1;
        while(i<AUTO_RANGE-1&&count>(unsigned)spans[i])i++;
        s->window=i;
    }
    const Sample*q=selected(s);
    rect(s,0,0,W,H,CONSOLE_BG);
    header(s);
    for(int row=0;row<3;row++){
        int level=grade(row,q?q->v[row]:MISS);
        panel_left(s,TOP+row*ROW,level);
        chart(s,row);
    }
    right_panels(s);
    if(s->popup)menu(s);
}
void draw_motion(Screen*s){
    if(!s->popup&&!s->dragging)right_panels(s);
}
const u8 *draw_strip(Screen*s){
    s->clipped=1;
    draw_motion(s);
    s->clipped=0;
    return s->strip;
}
static void seek(Screen*s,int end,int pin){
    int earliest=min(s->count,s->first+spans[s->window]);
    s->end=clamp(end,earliest,s->count);
    s->history=pin||s->end<s->count;s->cursor=0;
}
void gesture(Screen*s,int event,int x,int y){
    if(event==3){s->dragging=0;return;}
    if(event==0){
        s->startx=x;s->starty=y;s->startend=s->end;s->dragging=1;s->lastx=x;return;
    }
    if(!s->dragging)return;
    int span=spans[s->window],dx=x-s->startx;
    if(!s->popup&&s->starty>=TOP&&s->starty<H&&s->count&&(absdiff(x,s->startx)>7||s->dragging==2)){
        s->dragging=2;seek(s,(int)s->startend-dx*span/P,0);
    }
    if(event!=2)return;
    int prev=s->dragging;s->dragging=0;
    if(prev==2||absdiff(x,s->startx)>18||absdiff(y,s->starty)>20)return;
    if(s->popup==4){
        if(x>=689&&y>=49&&y<289){
            s->range_choice=(y-49)/40;
            if(s->range_choice==AUTO_RANGE)seek(s,s->count,0);
            else{
                s->window=s->range_choice;
                if(s->count)seek(s,s->end,s->history);
            }
        }
        s->popup=0;
    }else if(s->popup){
        if(y<108||y>366||x<106||x>694||(y>=293&&y<341&&x>=132&&x<282))s->popup=0;
        else if(!s->preview&&y>=293&&y<341&&x>=337&&x<667&&s->popup!=3){
            if(s->popup==2){s->pair=1;s->popup=3;}else s->popup=2;
        }
    }else if(y<43){
        if(x<150)s->popup=1;
        else if(x>=694)s->popup=4;
        else if(x>=153&&x<312&&s->history)seek(s,s->count,0);
    }else if(y>=TOP&&x>=X-8&&x<=X+P+8&&s->count){
        int col=clamp(x-X,0,P);
        int i=(int)s->end-span+(col*span+(span<P?P/2:P-1))/P;
        if(y<chart_top(PM)){
            for(int d=3;d>=0;d--){
                if(col>=d&&s->markers[col-d])i=s->markers[col-d];
                if(col+d<=P&&s->markers[col+d])i=s->markers[col+d];
            }
        }
        s->cursor=clamp(i,s->first,s->end);s->history=1;
    }
}
