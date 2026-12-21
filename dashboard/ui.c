#include "ui.h"
struct glyph {u16 off; signed char dx,dy; u8 w,h,advance;};
#include "font.h"
static const char alphabet[]=" ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-+:.%/\1\2\3()";
static const int spans[]={60,900,3600,21600,86400};
static const char *const labels[]={"1 min","15 min","1 h","6 h","24 h"};
static int absdiff(int a,int b){return a>b?a-b:b-a;}
static int min(int a,int b){return a<b?a:b;}
static int max(int a,int b){return a>b?a:b;}
static int clamp(int x,int a,int b){return max(a,min(b,x));}
static void put32(u8 *p,u32 x){for(int i=0;i<4;i++){p[i]=x;x>>=8;}}
void init(Screen *s){
    for(unsigned i=0;i<sizeof(*s);i++)((u8*)s)[i]=0;
    s->window=4;
    u8 *b=s->bmp;
    b[0]='B'; b[1]='M'; put32(b+2,HEADER+PIXELS);put32(b+10,HEADER);
    put32(b+14,40);put32(b+18,W);put32(b+22,H);b[26]=1;b[28]=24;put32(b+34,PIXELS);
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
    int hh=b[20]&31,mm=b[19]&63;
    int ext=(b[23]&128)&&(b[7]&128);
    q->clock=ext?stamp(2000+(b[23]&127),b[22]&127,b[21]&127,hh,mm,b[7]&63):0;
    *dated=q->clock>=631152000u; // ignore default dates before 2020
    if(!*dated)q->clock=(hh<24&&mm<60)?(u32)(hh*3600+mm*60):0;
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
void add(Screen *s,Sample q){
    if(!s->clock_fixed){s->clock=q.clock;s->clock_valid=1;}
    unsigned n=++s->count;
    s->ring[n%CAP]=q;
    s->first=n>CAP?n-CAP+1:1;
    if(!s->history)s->end=n;
    else if(s->end<s->first+spans[s->window] && n>CAP)
        s->end=s->first+spans[s->window];
    if(s->cursor<s->first)s->cursor=0;
}
static inline u8* pos(Screen*s,int x,int y){return s->bmp+HEADER+3*((H-1-y)*W+x);}
static inline void paint(u8*p,u32 c){p[0]=c;p[1]=c>>8;p[2]=c>>16;}
static void rect(Screen*s,int x,int y,int w,int h,u32 c){
    int x1=min(W,x+w),y1=min(H,y+h);
    x=max(0,x);y=max(0,y);
    if(x>=x1)return;
    for(int j=y;j<y1;j++){
        u8*p=pos(s,x,j);
        for(int i=x;i<x1;i++,p+=3)paint(p,c);
    }
}
static u32 mix(u32 a,u32 b,int n){
    u32 c=0;
    for(int i=0;i<24;i+=8)c|=((((a>>i)&255)*(256-n)+((b>>i)&255)*n)>>8)<<i;
    return c;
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
    if(font==2||font==4){
        int n=(c>='0'&&c<='9')?c-'0'+1:c=='-'?11:c=='.'?12:0;
        return glyphs+(font==2?148:235)+n;
    }
    return glyphs+(font==3?161:74*font)+i;
}
static int font_scale(const Screen*s,int f){
    return s->font||f==0?1:f==4?5:f==2?3:2;
}
static int width(const Screen*s,int f,const char*t){
    int n=0,scale=font_scale(s,f);
    while(*t)n+=glyph(s,f,*t++)->advance*scale;
    return n;
}
static int text(Screen*s,int x,int y,int f,u32 color,const char*t){
    int scale=font_scale(s,f);
    const u8 *bits=s->font?s->font+FONT_GLYPHS*sizeof(struct glyph):fallback_bits;
    while(*t){
        const struct glyph*g=glyph(s,f,*t++);
        for(int j=0;j<g->h*scale;j++)for(int i=0;i<g->w*scale;i++){
            int p=(j/scale)*g->w+i/scale;
            int a=(bits[g->off+(p>>2)]>>((p&3)*2))&3;
            int xx=x+i+g->dx*scale,yy=y+j+g->dy*scale;
            if(a&&(unsigned)xx<W&&(unsigned)yy<H){
                u8*dst=pos(s,xx,yy);
                paint(dst,a==3?color:mix(dst[0]+(dst[1]<<8)+(dst[2]<<16),color,a*85));
            }
        }
        x+=g->advance*scale;
    }
    return x;
}
int artwork_valid(const u8*data,unsigned size){
    if(size!=16+FONT_GLYPHS*sizeof(struct glyph)+((FONT_BYTES+1)&~1u)+4*W*H)return 0;
    static const char magic[]="LAM01V1";
    for(unsigned i=0;i<sizeof magic;i++)if(data[i]!=(u8)magic[i])return 0;
    const struct glyph*glyphs=(const struct glyph*)(data+16);
    for(unsigned i=0;i<FONT_GLYPHS;i++){
        const struct glyph*g=&glyphs[i];
        if(g->off+(g->w*g->h+3u)/4u>FONT_BYTES)return 0;
    }
    return 1;
}
void artwork_attach(Screen*s,const u8*data){
    s->font=data+16;
    s->splash=(const u16*)(s->font+FONT_GLYPHS*sizeof(struct glyph)+((FONT_BYTES+1)&~1u));
}
void draw_power(Screen*s,int off,unsigned brightness){
    if(s->splash){
        const u16*p=s->splash+(off?W*H:0);
        for(int y=0;y<H;y++){
            u8*dst=pos(s,0,y);
            for(int x=0;x<W;x++,dst+=3){
                unsigned rgb=*p++;
                dst[2]=((rgb>>11)*255/31)*brightness/256;
                dst[1]=(((rgb>>5)&63)*255/63)*brightness/256;
                dst[0]=((rgb&31)*255/31)*brightness/256;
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
#define READ_X 500
#define TOP 47
#define ROW 144
#define HEIGHT 138
#define RIGHT 794

/* RGB colors are ordered Good, Medium, Bad, and unknown. */
static const u32 line_day[]={0x12865c,0xa96a00,0xd33c30,0x647882};
static const u32 line_night[]={0x64d2a3,0xf2bf57,0xff7c72,0x8799a6};
static const u32 reading_day[]={0x0f4033,0x513509,0x5b2220,0x425862};
static const u32 panel_day[]={0xc2efdd,0xffe3aa,0xffc8bf,0xe5edf1};
static const u32 panel_night[]={0x0e2e27,0x302613,0x38191c,0x131d26};
static const u32 edge_day[]={0x86c7b1,0xdfb971,0xe9a198,0xb5c4cc};
static const int lower[]={5,800,5}, upper[]={15,1200,10};
static const int bottom[]={0,400,0}, ceiling[]={55,1600,15};
static const char *const names[]={"PM2.5","CO\3","HCHO"};
static const char *const units[]={"(\1g/m\2)","(ppm)","(mg/m\2)"};
static const char *const grades[]={"Good","Medium","Bad",""};

static int night_mode(const Screen*s){
    if(s->theme)return s->theme==2;
    if(!s->clock_valid)return 0;
    unsigned hour=s->clock/3600%24;
    return hour>=20||hour<7;
}
static int grade(int sensor, int value){
    if(value==MISS)return 3;
    return value<=lower[sensor]?0:value<=upper[sensor]?1:2;
}
static int strength(int sensor,int value){
    if(value==MISS)return 0;
    int a=bottom[sensor],b=upper[sensor],c=ceiling[sensor];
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
    if(!s->end)return 0;
    return &s->ring[(s->cursor?s->cursor:s->end)%CAP];
}
static int corner(int y){
    static const u8 inset[16]={12,10,8,7,6,5,4,3,3,2,2,1,1,1,0,0};
    int a=min(y,HEIGHT-1-y);
    return a<16?inset[a]:0;
}
static void panel(Screen*s,int y,int start,int night,int level){
    u32 start_color=night?0x090e14:0xffffff;
    u32 end_color=(night?panel_night:panel_day)[level];
    const u32 edge=night?mix(end_color,0xc3cfda,21):edge_day[level];
    u32 gradient[RIGHT-6];
    for(int x=start;x<RIGHT;x++){
        int ratio=clamp((x-(night?385:294))*256/(night?196:280),0,256);
        gradient[x-6]=mix(start_color,end_color,ratio);
    }
    for(int j=0;j<HEIGHT;j++){
        int inset=corner(j),first=max(start,6+inset),end=RIGHT-inset;
        int previous=corner(clamp(j-1,0,HEIGHT-1)),next=corner(clamp(j+1,0,HEIGHT-1));
        int stroke=max(previous,next);
        u8*p=pos(s,first,y+j);
        for(int x=first;x<end;x++,p+=3){
            u32 rgb=gradient[x-6];
            if(j==0||j==HEIGHT-1||x<=6+stroke||x>=RIGHT-1-stroke)
                rgb=mix(rgb,edge,night?215:133+max(0,x-405)/4);
            paint(p,rgb);
        }
    }
}
static void blend_rect(Screen*s,int x,int y,int w,int h,u32 rgb,int alpha){
    int band=(y-TOP)/ROW,top=TOP+band*ROW;
    for(int j=max(y,top+1);j<min(y+h,top+HEIGHT-1);j++){
        int end=min(x+w,RIGHT-2-corner(j-top));
        int start=max(x,READ_X);
        if(start>=end)continue;
        u8*p=pos(s,start,j);
        for(int i=start;i<end;i++,p+=3)
            paint(p,mix(p[0]|(p[1]<<8)|(p[2]<<16),rgb,alpha));
    }
}
static void backdrop(Screen*s,int chan,int y,int value,int night,int level){
    if(value==MISS)return;
    const u32 hue=(night?line_night:line_day)[level];
    unsigned phase=s->motion[chan]>>4;
    int power=s->intensity[chan];
    if(chan==PM){
        for(int i=0;i<32+power/3;i++){
            u32 a=hash(i+301),b=hash(i+700);
            unsigned p=((a&255u)+phase*(1u+(b&1u)))&255u;
            int x=542+((a>>8)%270)-(int)(p>>3)+wave((b>>12)+phase)/11;
            int dy=p*162/256-14+wave((a>>24)+phase)/18;
            if(x<READ_X+7||x>RIGHT-7||dy<42||dy>132)continue;
            int r=(i%11==0)?3:(i%4==0)?2:1;
            int alpha=(38+((a>>20)&63))*min(dy-39,16)/16;
            if(x<690)alpha=alpha*2/5;
            blend_rect(s,x-r-1,y+dy-r-1,2*r+2,2*r+2,hue,alpha/4);
            blend_rect(s,x-r,y+dy-r,2*r,2*r,hue,alpha);
        }
    }else{
        /* Sample smooth, moving fields on a coarse grid and interpolate.
           Fixed-point arithmetic keeps the ARM9 render free of float math. */
        enum { STEP=8, COLS=38 };
        int rows[2][COLS];
        for(int gy=0;gy<=HEIGHT;gy+=STEP){
            int *next=rows[(gy/STEP)&1],*prev=rows[1-((gy/STEP)&1)];
            for(int j=0;j<COLS;j++){
                unsigned u=8*j,v=gy;
                int a;
                if(chan==CO2){
                    int w=wave(2*u+phase)+wave(2*v-phase);
                    int k=wave(7*u+phase+w/3)+wave(5*v-phase+w/4);
                    int l=wave(3*u-4*v+wave(5*u+3*v+phase)/3)+wave(u+3*v+phase);
                    a=min(127,(3*ridge(k,3)+ridge(l,2))/3);
                }else{
                    int w=wave(2*u+2*v-phase)+wave(5*v+phase);
                    int k=wave(3*u+2*v+phase+w/2)+wave(5*v-3*u-phase);
                    int l=wave(3*k+2*v+phase+wave(u+phase)/2);
                    int intensity=max(0,l);
                    a=intensity*intensity/127+ridge(k,2)/4;
                }
                next[j]=a*(42+power/3)/127;
            }
            if(!gy)continue;
            for(int k=0;k<STEP;k++){
                int yy=gy-STEP+k;
                if(yy<1||yy>=HEIGHT-1)continue;
                int end=RIGHT-2-corner(yy);
                int vertical=min(256,38+max(0,yy-23)*8);
                u8*p=pos(s,READ_X,y+yy);
                for(int x=READ_X;x<end;x++,p+=3){
                    int column=(x-READ_X)/STEP,t=(x-READ_X)%STEP;
                    int a=prev[column]*(STEP-t)+prev[column+1]*t;
                    int b=next[column]*(STEP-t)+next[column+1]*t;
                    int weight=min(256,40+max(0,x-650)*2)*vertical/256;
                    int alpha=((a*(STEP-k)+b*k)/64)*weight/256;
                    if(alpha)paint(p,mix(p[0]|(p[1]<<8)|(p[2]<<16),hue,alpha));
                }
            }
        }
        /* The final six scanlines use the same gradient and panel border. */
    }
}
void advance_motion(Screen*s,unsigned ticks){
    const Sample*q=selected(s);
    for(int i=0;i<3;i++){
        int desired=q?strength(i,q->v[i]):0;
        int change=desired-s->intensity[i];
        if(change)s->intensity[i]+=change>0?max(1,change/9):min(-1,change/9);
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
static void trace_column(Screen*s,int x,int a,int b,int y,int h,int good,int bad,const u32*pal,int dark){
    int peak=min(a,b),trough=max(a,b);
    for(int j=max(y,peak-1);j<=min(y+h,trough+1);j++)
        rect(s,x,j,1,1,pal[j>=good?0:j>=bad?1:2]);
    if(dark&&x<X+P){
        int n=min(h+1,trough+2-y);
        for(int j=n;j<=h;j++){
            u8*p=pos(s,x,y+j);
            paint(p,mix(p[0]|(p[1]<<8)|(p[2]<<16),pal[j+y>=good?0:j+y>=bad?1:2],(h-j)/4+5));
        }
    }
}
static void chart(Screen*s,int row,int night){
    int top=chart_top(row),h=chart_height(row),hi=ceiling[row],lo=bottom[row];
    int span=spans[s->window],en=(int)s->end,st=en-span;
    int first=max(st,(int)s->first);
    u32 ink=night?0xbfcdd4:0x425862,grid=night?0x202c38:0xd9e4e9;
    const u32*pal=night?line_night:line_day;
    for(int i=first;i<=en&&s->count;i++){
        int v=s->ring[i%CAP].v[row];
        if(v!=MISS&&v>=hi)hi=v+max(1,v/12);
        if(v!=MISS&&v<lo)lo=v;
    }
    int good=map_y(lower[row],lo,hi,top,h),bad=map_y(upper[row],lo,hi,top,h);
    char str[16];
    for(int j=0;j<=6;j++)rect(s,X+P*j/6,top,1,h+1,grid);
    value(str,row,lower[row]);right(s,42,good+5,night?pal[1]:ink,str);
    value(str,row,upper[row]);right(s,42,bad+5,night?pal[2]:ink,str);
    int midnight=-1;
    if(s->count&&s->clock_valid){
        int secs=s->ring[s->end%CAP].clock%86400,delta=span-secs;
        if(delta>0&&delta<span)midnight=X+delta*P/span;
    }
    if(midnight>=X)dashed(s,midnight,top,h+1,night?0x526372:0x8298a4,1);
    dashed(s,X,good,P,night?mix(0x090e14,pal[1],113):0x9eaab0,0);
    dashed(s,X,bad,P,night?mix(0x090e14,pal[2],113):0x9eaab0,0);
    int px=0,py=0,connected=0;
    for(int i=first;i<=en&&s->count;){
        int xx=X+(i-st)*P/span,j=min(en+1,st+((xx-X+1)*span+P-1)/P);
        if(j<=i)j=i+1;
        int peak=-1,trough=MISS,entry=MISS,last=MISS,gap=0;
        for(;i<j;i++){
            int v=s->ring[i%CAP].v[row];
            if(v==MISS){gap=1;continue;}
            if(entry==MISS)entry=v;
            last=v;peak=max(peak,v);trough=min(trough,v);
        }
        if(last==MISS){connected=0;continue;}
        int start_y=map_y(entry,lo,hi,top,h);
        if(connected&&!gap&&xx>px){
            int yy=py;
            for(int x=px+1;x<xx;x++){
                int z=py+(start_y-py)*(x-px)/(xx-px);
                trace_column(s,x,yy,z,top,h,good,bad,pal,night);yy=z;
            }
            start_y=yy;
        }
        trace_column(s,xx,min(start_y,map_y(peak,lo,hi,top,h)),max(start_y,map_y(trough,lo,hi,top,h)),top,h,good,bad,pal,night);
        px=xx;py=map_y(last,lo,hi,top,h);connected=!gap;
    }
    const Sample*q=selected(s);
    if(q&&q->v[row]!=MISS){
        int x=s->cursor?X+((int)s->cursor-st)*P/span:X+P;
        if(s->cursor)rect(s,x,top,1,h+1,ink);
        int y=map_y(q->v[row],lo,hi,top,h);
        disk(s,x,y,5,pal[grade(row,q->v[row])]);
        disk(s,x,y,2,night?pal[grade(row,q->v[row])]:0xffffff);
    }else if(!s->count){
        center(s,X+P/2,top+h/2+7,0,ink,"Waiting for readings");
    }
    if(row!=GAS)return;
    unsigned t=s->count?s->ring[s->end%CAP].clock:0;
    for(int j=0;j<=6;j++){
        int ago=span*(6-j)/6;
        if(s->clock_valid&&s->count)hm(str,(t%86400+86400-ago)%86400,span<=60);
        else if(!ago){str[0]='0';str[1]=0;}
        else{
            str[0]='-';char*p=num(str+1,span>=3600?ago/3600:span>=900?ago/60:ago,1);
            *p++=span>=3600?'h':span>=900?'m':'s';*p=0;
        }
        if(midnight>=0&&absdiff(X+P*j/6,midnight)<27)continue;
        if(j==6)right(s,498,465,ink,str);
        else center(s,X+P*j/6,465,0,ink,str);
    }
    if(midnight>=0)center(s,midnight,465,0,night?0xffffff:0x152d37,"00:00");
}
static void readings(Screen*s,int row,int night,int level,const Sample*q){
    int y=TOP+ROW*row, v=q?q->v[row]:MISS;
    u32 c=(night?line_night:reading_day)[level];
    u32 ink=night?0xf4f4ef:c;
    char str[16];
    int end=text(s,514,y+36,3,ink,names[row]);
    text(s,end+8,y+35,0,ink,units[row]);
    right(s,775,y+34,c,grades[level]);
    value(str,row,v);
    int font=width(s,4,str)>267?2:4;
    end=text(s,511,y+116,font,c,str);
    if(row!=PM||!q||q->fine==MISS||q->coarse==MISS||end>686)return;
    int x=max(end+12,583);
    value(str,PM,q->fine);right(s,x+76,y+80,ink,str);
    value(str,PM,q->coarse);right(s,x+76,y+106,ink,str);
    text(s,x,y+80,0,ink,"PM1");text(s,x,y+106,0,ink,"PM10");
}
static void wifi_icon(Screen*s,int x,int y,u32 c){
    disk(s,x,y,2,c);
    for(int r=7;r<=13;r+=6)for(int dx=-r*3/4;dx<=r*3/4;dx++){
        int dy=r;while(dy*dy+dx*dx>r*r)dy--;
        rect(s,x+dx,y-dy-1,1,2,c);
    }
}
static void header(Screen*s,int night){
    u32 bg=night?0:0x172e37,ink=0xf4f8fa,muted=0xb9c9d4;
    rect(s,0,0,W,43,bg);
    wifi_icon(s,28,30,(s->wifi==2||s->wifi==6)?0x86f5cf:ink);text(s,49,27,0,ink,"Wi-Fi");
    if(s->history){
        pill(s,165,4,142,36,0x354d55);
        center(s,236,27,0,ink,"Back to live");
    }else if(s->clock_valid&&s->count){
        int secs=s->ring[s->end%CAP].clock%86400,span=spans[s->window];
        if(secs>0&&secs<span){
            int x=clamp(X+P*(span-secs)/span,117,486);
            right(s,x-12,27,ink,"Yesterday");
            rect(s,x,12,1,18,muted);
            text(s,x+12,27,0,ink,"Today");
        }else center(s,269,27,0,ink,"Today");
    }
    disk(s,550,21,8,s->stale?0x3c2729:0x24433d);
    disk(s,550,21,4,s->stale?0xff7c72:0x75d7a3);
    char time[10];
    if(s->clock_valid)hm(time,s->clock%86400,0);
    else {time[0]='-';time[1]='-';time[2]=':';time[3]='-';time[4]='-';time[5]=0;}
    text(s,564,30,1,ink,time);
    pill(s,694,3,95,37,night?0x141b23:0x354d55);
    center(s,729,28,0,ink,labels[s->window]);
    for(int i=0;i<4;i++)rect(s,765+i,19+i,8-2*i,1,ink);
}
static void menu(Screen*s){
    u32 bg=0x172e37,ink=0xf3f8ff,accent=0x86f5cf;
    if(s->popup==4){
        pill(s,689,44,100,211,bg);
        for(int i=0;i<5;i++){
            if((int)s->window==i)pill(s,694,49+40*i,90,36,0x354d55);
            center(s,739,73+40*i,0,ink,labels[i]);
        }
        return;
    }
    pill(s,106,108,588,258,bg);
    text(s,132,147,1,ink,"Wi-Fi and clock");
    const char*status=(s->wifi==2||s->wifi==6)?"Radio connected":"Radio offline";
    text(s,132,185,0,accent,s->preview?"Simulated sensor readings":status);
    text(s,132,217,0,ink,s->clock_valid?"Time received from the meter":"Waiting for time");
    text(s,132,248,0,ink,"Tap the clock to change display theme.");
    pill(s,132,293,150,48,0x354d55);center(s,207,323,0,ink,"Close");
    if(!s->preview){
        pill(s,337,293,330,48,0x354d55);
        center(s,502,323,0,accent,s->popup==2?"Confirm pairing":s->popup==3?"Request sent":"Pair original Wi-Fi module");
    }
}
void draw(Screen*s){
    int night=night_mode(s);
    const Sample*q=selected(s);
    rect(s,0,0,W,H,night?0:0xedf2f4);
    header(s,night);
    for(int i=0;i<3;i++){
        int v=q?q->v[i]:MISS,l=grade(i,v),y=TOP+i*ROW;
        panel(s,y,6,night,l);backdrop(s,i,y,v,night,l);
        chart(s,i,night);readings(s,i,night,l,q);
    }
    if(s->popup)menu(s);
}
void draw_motion(Screen*s){
    if(s->popup||s->dragging)return;
    int night=night_mode(s);
    const Sample*q=selected(s);
    for(int i=0;i<3;i++){
        int v=q?q->v[i]:MISS,l=grade(i,v),y=TOP+i*ROW;
        panel(s,y,READ_X,night,l);backdrop(s,i,y,v,night,l);
        readings(s,i,night,l,q);
    }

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
        if(x>=689&&y>=49&&y<249){
            s->window=(y-49)/40;
            if(s->count)seek(s,s->end,s->history);
        }
        s->popup=0;
    }else if(s->popup){
        if(y<108||y>366||x<106||x>694||(y>=290&&x<=288))s->popup=0;
        else if(!s->preview&&y>=290&&x>=337&&s->popup!=3){
            if(s->popup==2){s->pair=1;s->popup=3;}else s->popup=2;
        }
    }else if(y<43){
        if(x<99)s->popup=1;
        else if(x>=694)s->popup=4;
        else if(x>=530&&x<654)s->theme=(s->theme+1)%3;
        else if(x>=153&&x<312&&s->history)seek(s,s->count,0);
    }else if(y>=TOP&&x>=X-8&&x<=X+P+8&&s->count){
        int i=(int)s->end-span+clamp(x-X,0,P)*span/P;
        s->cursor=clamp(i,s->first,s->end);s->history=1;
    }
}
