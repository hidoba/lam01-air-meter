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
#define STRIP_X 500
#define STRIP_Y 47
#define STRIP_W (W-STRIP_X)
#define STRIP_H 426
#define TILE 3
#define TILE_COLUMNS (STRIP_W/TILE)
#define MURAL_ROWS (STRIP_H/TILE)
#define SAMPLE_BATCH 40
#define SAMPLE_BATCHES ((CAP+SAMPLE_BATCH-1)/SAMPLE_BATCH+1)
enum {PM,CO2,GAS};
enum { AUTO_RANGE=5 };
enum { HELD=1, AFTER_GAP=2 };
typedef struct { u32 clock; u16 v[3],fine,coarse,flags; } Sample;
// Plot units retain fractional concentrations down to 1/20 of a raw unit.
#define PLOT_SCALE 20
typedef struct { int low,high,first,last; u16 raw_peak; u8 gap; unsigned peak_at; } Bucket;
typedef struct {
    unsigned count,end,first,window,history,cursor;
    int startx,starty,lastx,dragging;
    unsigned startend,range_choice;
    int wifi,popup,pair,stale,fullclock,preview,battery,listening;
    unsigned clock,motion[3],polls,minute,rate,aligned,missed,anchor,offset;
    int clock_valid,clock_fixed,intensity[3];
    int clipped,art_grade[3];
    const u8 *font;
    const u16 *splash,*mural;
    Sample ring[CAP];
    u8 bmp[HEADER+PIXELS];
    u8 strip[HEADER+STRIP_W*STRIP_H*3];
    Bucket batches[SAMPLE_BATCHES][3];
    Bucket columns[432];
    unsigned markers[432];
    int bins[256];
    u32 tiles[3][46][TILE_COLUMNS];
} Screen;
void init(Screen *);
int artwork_valid(const u8 *data,unsigned size);
void artwork_attach(Screen *,const u8 *data);
void draw_countdown(Screen *,unsigned remaining);
void draw_power(Screen *,int off,unsigned brightness);
void draw(Screen *);
void draw_motion(Screen *);
const u8 *draw_strip(Screen *);
void advance_motion(Screen *,unsigned ticks);
void add(Screen *,Sample);
void replace_latest(Screen *,Sample);
void gesture(Screen *,int event,int x,int y);
u32 stamp(int y,int m,int d,int h,int min,int s);
int decode(Sample *,const u8 *,int,int *,int *);
#endif
