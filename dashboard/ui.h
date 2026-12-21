#ifndef LAM_UI
#define LAM_UI
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
#define W 800
#define H 480
#define CAP 86401
#define MISS 65535
#define HEADER 54
#define PIXELS (W*H*3)
enum {PM,CO2,GAS};
typedef struct { u32 clock; u16 v[3],fine,coarse; } Sample;
typedef struct {
    unsigned count,end,first,window,history,cursor;
    int startx,starty,lastx,dragging;
    unsigned startend;
    int wifi,popup,pair,stale,fullclock,preview;
    unsigned clock,motion[3];
    int clock_valid,clock_fixed,theme,intensity[3];
    const u8 *font;
    const u16 *splash;
    Sample ring[CAP];
    u8 bmp[HEADER+PIXELS];
} Screen;
void init(Screen *);
int artwork_valid(const u8 *data,unsigned size);
void artwork_attach(Screen *,const u8 *data);
void draw_power(Screen *,int off,unsigned brightness);
void draw(Screen *);
void draw_motion(Screen *);
void advance_motion(Screen *,unsigned ticks);
void add(Screen *,Sample);
void gesture(Screen *,int event,int x,int y);
u32 stamp(int y,int m,int d,int h,int min,int s);
int decode(Sample *,const u8 *,int,int *,int *);
#endif
