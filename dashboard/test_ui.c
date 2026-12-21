/* Host-only renderer tests and optional framebuffer examples. */
#include "ui.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static Screen s;

static void tap(int x,int y){
    gesture(&s,0,x,y);
    gesture(&s,2,x,y);
}
static void save(const char*name){
    FILE *f=fopen(name,"wb");assert(f);
    assert(fwrite(s.bmp,1,sizeof(s.bmp),f)==sizeof(s.bmp));
    assert(fclose(f)==0);
}
static u8 *load(const char*file){
    FILE *f=fopen(file,"rb");assert(f);
    assert(fseek(f,0,SEEK_END)==0);
    long n=ftell(f);assert(n>0&&n<=0x190000);
    rewind(f);
    u8 *data=malloc(n);assert(data);
    assert(fread(data,1,n,f)==(unsigned)n);
    assert(fclose(f)==0);
    assert(artwork_valid(data,n));
    return data;
}
static void demo(void){
    static const int key[][3]={
        {8,760,3},{13,831,4},{8,630,3},{22,580,3},{7,607,4},{24,770,7},
        {51,914,4},{15,835,6},{7,647,4},{6,779,3},{5,1090,2},{6,1450,3},
        {4,1210,3},{4,796,2},{5,566,2},{5,635,2},{14,793,3},{21,909,4},
        {11,1020,7},{7,910,5},{4,948,12},
    };
    unsigned start=stamp(2026,12,20,12,0,0);
    for(unsigned i=0;i<CAP;i++){
        unsigned part=i/4320, frac=i%4320;
        Sample q={start+i,{0,0,0},3,8};
        for(unsigned j=0;j<3;j++){
            int a=key[part][j],b=key[part<20?part+1:20][j];
            int wiggle=i==CAP-1?0:(int)((i/97+i/271)%5)-2;
            if(j==1)wiggle*=9;
            if(j==2)wiggle=wiggle>0?1:0;
            q.v[j]=a+(b-a)*(int)frac/4320+wiggle;
        }
        add(&s,q);
    }
    for(int i=0;i<31;i++)advance_motion(&s,8);
    draw(&s);save("dashboard/build/pixel-demo.bmp");
    draw_power(&s,0,256);save("dashboard/build/boot-demo.bmp");
    draw_power(&s,1,256);save("dashboard/build/shutdown-demo.bmp");
}
int main(int argc,char**argv){
    Sample a;
    int radio,dated;
    u8 p[26]={0x55,0xaa,0x81,0xe3,0x68,0xc0,0x50,0,0,16,0,0,0,0,0,15,0x21,0,24,0xea,0x72,0,0,0,0x44,0xbb};
    assert(!decode(&a,p,25,&radio,&dated));
    assert(decode(&a,p,26,&radio,&dated)&&radio==2&&!dated);
    assert(a.clock==18*3600+42*60 && a.fine==MISS && a.coarse==MISS);
    assert(a.v[CO2]==872 && a.v[PM]==16 && a.v[GAS]==80);
    p[23]=0x9a;p[7]=0xa5;p[21]=21;p[22]=12;
    assert(decode(&a,p,26,&radio,&dated)&&dated);
    assert(a.clock==stamp(2026,12,21,18,42,37)&&a.fine==15&&a.coarse==24);
    p[21]|=128;p[22]|=128;p[7]|=64;
    assert(decode(&a,p,26,&radio,&dated)&&dated);
    assert(a.v[CO2]==MISS&&a.v[PM]==MISS&&a.v[GAS]==MISS&&a.fine==MISS&&a.coarse==MISS);
    assert(stamp(2024,2,29,23,59,59)+1==stamp(2024,3,1,0,0,0));
    assert(!stamp(2026,2,29,0,0,0)&&!stamp(2100,1,1,0,0,0));
    assert(stamp(2020,1,1,0,0,0)==631152000u);
    u8 *assets=argc>1?load(argv[1]):NULL;
    init(&s);if(assets)artwork_attach(&s,assets);
    draw(&s);
    assert(!memcmp(s.bmp,"BM",2));
    tap(26,22);assert(s.popup==1);
    tap(480,316);assert(!s.pair&&s.popup==2);
    tap(217,318);assert(!s.pair&&!s.popup);
    for(unsigned i=0;i<CAP;i++){
        Sample q={stamp(2026,12,21,0,0,0)+i,{15+i%3,810+i%25,4},11,22};
        if(i==28200)q.v[GAS]=305;
        if(i==1210)q.v[PM]=MISS;
        add(&s,q);
    }
    assert(s.first==1&&s.end==CAP);
    assert(s.window==4);draw(&s);
    unsigned peak=0,gap=0;
    for(unsigned i=0;i<432;i++)peak|=s.columns[i].high==305;
    assert(peak);
    assert(s.batches[(1211/SAMPLE_BATCH)%SAMPLE_BATCHES][PM].gap);
    Sample newest=s.ring[s.count%CAP];
    newest.v[GAS]=990;replace_latest(&s,newest);draw(&s);
    assert(s.columns[431].high==990);
    newest.v[GAS]=4;replace_latest(&s,newest);
    for(unsigned i=0;i<3;i++)advance_motion(&s,5);
    const u8*strip=draw_strip(&s);
    assert(strip[0]=='B'&&strip[1]=='M');
    draw_motion(&s);
    for(int j=0;j<STRIP_H;j++){
        const u8*line=s.bmp+HEADER+3*((H-STRIP_Y-STRIP_H+j)*W+STRIP_X);
        gap|=memcmp(line,strip+HEADER+j*STRIP_W*3,STRIP_W*3)!=0;
    }
    assert(!gap);

    tap(54,150);assert(s.cursor==1&&s.history);
    add(&s,a);assert(s.first==2&&!s.cursor&&s.end==CAP+1);
    tap(727,22);tap(739,65);assert(s.window==0);
    gesture(&s,0,54,122);gesture(&s,1,485,122);gesture(&s,2,485,122);
    assert(s.end==CAP-59&&s.history);
    tap(270,209);assert(s.cursor<s.end);
    draw(&s);
    tap(235,22);assert(!s.history&&!s.cursor&&s.end==s.count);
    Sample edge={stamp(2099,12,31,23,59,59),{65534,4999,16383},65534,65534};
    add(&s,edge);draw(&s);
    for(int i=0;i<5;i++){
        tap(730,22);tap(735,65+40*i);assert((int)s.window==i);
        draw(&s);advance_motion(&s,5);draw_motion(&s);
    }
    if(argc>2){
        init(&s);if(assets)artwork_attach(&s,assets);
        demo();
    }
    free(assets);
    printf("Stock/extended status, clock, pairing, charts, scrollback and rendering passed. Screen bytes %zu\n",sizeof(s));
}
