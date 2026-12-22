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
static unsigned pixel(int x,int y){
    const u8*p=s.bmp+HEADER+3*((H-1-y)*W+x);
    return p[0]|(p[1]<<8)|(p[2]<<16);
}
static void check_auto_range(void){
    init(&s);draw(&s);
    assert(s.range_choice==AUTO_RANGE&&s.window==1);
    Sample q={0,{8,710,4},3,12,0};
    for(unsigned t=0;t<=21600;t++){
        q.clock=t;add(&s,q);
        if(t==899||t==3599||t==21599){
            draw(&s);assert(s.window==(t==899?1u:t==3599?2u:3u));
        }
        if(t==900||t==3600||t==21600){
            draw(&s);assert(s.window==(t==900?2u:t==3600?3u:4u));
        }
    }
    tap(730,22);tap(739,105);draw(&s);
    assert(s.range_choice==1&&s.window==1);
    add(&s,q);draw(&s);assert(s.window==1);
    tap(270,110);assert(s.history);
    tap(730,22);tap(739,265);draw(&s);
    assert(s.range_choice==AUTO_RANGE&&s.window==4&&!s.history&&!s.cursor);

    // A stock controller supplies only hours and minutes.
    init(&s);s.clock_fixed=1;
    for(int m=0;m<=15;m++){
        q.clock=(86340+m*60)%86400;
        for(int i=0;i<25;i++)add(&s,q);
        if(m==14){draw(&s);assert(s.window==1);}
    }
    draw(&s);assert(s.window==2);

    // Poll cadence and a midnight crossing must not change the thresholds.
    init(&s);s.clock_fixed=s.fullclock=1;
    q.clock=stamp(2026,1,1,23,50,0);
    for(int i=0;i<450;i++){add(&s,q);q.clock+=2;}
    draw(&s);assert(s.window==1);
    s.stale=1;add(&s,q);draw(&s);assert(s.window==1);
    gesture(&s,0,250,140);
    s.stale=0;add(&s,q);draw(&s);assert(s.window==1);
    gesture(&s,2,250,140);draw(&s);assert(s.history&&s.window==1);
    tap(225,23);draw(&s);assert(!s.history&&s.window==2);
    q.clock+=3600;add(&s,q);draw(&s);assert(s.count==1&&s.window==1);
}
static void check_scale_and_motion(int preview){
    s.range_choice=s.window=0;s.battery=4;s.wifi=2;
    for(unsigned i=0;i<=61;i++){
        Sample q={11*3600+59*60-1+i,{i?8+(i/4)%3:80,760+i*3,3+i/7},3,12,0};
        if(i==61)q.v[PM]=10;
        add(&s,q);
    }
    for(int i=0;i<30;i++)advance_motion(&s,5);
    draw(&s);
    // The earlier spike of 80 is outside the visible minute. Peak 10 -> 0..12.
    assert(pixel(485,175-184*118/240)==0xffdc79);
    for(int x=54;x<=485;x++){
        assert(pixel(x,175)==0x7373aa);
        assert(pixel(x,319)==0x7373aa);
        assert(pixel(x,445)==0x7373aa);
    }
    // The PM planet survives both a loaded sky and the procedural fallback.
    unsigned planet=s.tiles[PM][20][48],sky=s.tiles[PM][20][82];
    assert(((planet>>8)&255)>((sky>>8)&255)+40);
    int shades=0;
    for(int y=1;y<46;y++)
        shades+=s.tiles[CO2][y][74]!=s.tiles[CO2][y-1][74];
    assert(shades>=3);
    if(preview)save(s.mural?"dashboard/build/pm-scale.bmp":"dashboard/build/pm-fallback.bmp");
    const u8*strip=draw_strip(&s);
    advance_motion(&s,40);
    draw_motion(&s);
    for(int row=0;row<3;row++){
        int changed[3]={0};
        for(int y=4;y<134;y++){
            int j=144*row+y;
            const u8*before=strip+HEADER+3*((STRIP_H-1-j)*STRIP_W);
            const u8*after=s.bmp+HEADER+3*((H-1-STRIP_Y-j)*W+STRIP_X);
            if(memcmp(before,after,3*STRIP_W))changed[y/46]++;
        }
        assert(changed[0]&&changed[1]&&changed[2]);
    }
    s.history=1;s.end=61;draw(&s);
    // The old spike re-enters at the left edge, without shrinking the line.
    assert(pixel(54,51)==0xff586d);
    assert(pixel(485,175-183*118/240)==0xffdc79);
    s.history=0;s.end=62;
    Sample zero={43201,{0,950,10},0,3,0};
    add(&s,zero);draw(&s);
    assert(s.ring[s.count].v[PM]==0&&pixel(485,175)!=0x69f7b7);
    for(int i=0;i<61;i++)add(&s,zero);
    draw(&s);
    assert(pixel(485,175)==0x69f7b7);
    const int ppm[]={800,801,805,1499,1500};
    const unsigned color[]={0x69f7b7,0xffdc79,0xffdc79,0xffdc79,0xff586d};
    for(int big=0;big<2;big++)for(int i=0;i<5;i++){
        zero.v[CO2]=big?2400:ppm[i];
        for(int j=0;j<20;j++)add(&s,zero);
        zero.v[CO2]=ppm[i];
        for(int j=0;j<60;j++)add(&s,zero);
        draw(&s);
        int range=(big?2600:1600)-400;
        int y=319-(ppm[i]-400)*118/range;
        if(ppm[i]>800 && y==319-400*118/range)y--;
        if(ppm[i]==1499 && y==319-1100*118/range)y++;
        assert(pixel(485,y)==color[i]&&pixel(350,y)==color[i]);
    }
}
static void check_clipped(void){
    for(int spike=200;spike<=400;spike+=200){
        init(&s);s.range_choice=s.window=0;
        Sample q={0,{1,600,4},1,2,0};
        for(int i=0;i<60;i++){
            q.v[PM]=i==50?spike:1;
            add(&s,q);
        }
        draw(&s);
        // Inspect between the original spike marker and the live dot.
        assert(pixel(450,57)==(spike==200?0xffdc79:0xff586d));
    }
}
static void check_averages(void){
    init(&s);
    for(int i=1;i<=80;i++){
        Sample q={i,{i,600+i,i},3,12,0};
        add(&s,q);
    }
    // A ramp gives exact fractional means at a summary boundary.
    Bucket*b=s.batches[80/SAMPLE_BATCH];
    assert(b[PM].last==1410&&b[CO2].last==13510&&b[GAS].last==1560);
    assert(s.ring[80].v[PM]==80&&s.ring[80].v[CO2]==680&&s.ring[80].v[GAS]==80);
    Sample next={81,{MISS,681,81},3,12,0};
    add(&s,next);
    next.v[PM]=4;next.v[CO2]=682;next.v[GAS]=82;
    add(&s,next);
    assert(b[PM].gap&&b[PM].last==80&&b[CO2].last==13550&&b[GAS].last==1600);
    next.v[GAS]=87;replace_latest(&s,next);
    assert(b[GAS].last==1620&&s.count==82);
    s.history=1;s.end=80;
    for(int i=0;i<5;i++){
        s.range_choice=s.window=i;draw(&s);assert(s.columns[431].last==1560);
    }
    init(&s);s.clock_fixed=1;
    for(int i=0;i<=60;i++){
        Sample q={i<10?86340:i<35?0:i<60?60:120,{i,600+i,i},0,0,0};
        add(&s,q);
    }
    assert(s.rate==25&&s.ring[s.count].clock==120);
    assert(s.ring[s.count-60].v[PM]==35&&s.ring[s.count-60].flags!=HELD);
    assert(s.ring[s.count-59].v[PM]==35&&s.ring[s.count-59].flags==HELD);
    s.range_choice=s.window=0;draw(&s);tap(54,140);
    assert(s.cursor==s.count-60&&s.ring[s.cursor].clock==60);
    tap(225,23);
    for(int i=1;i<=30;i++){
        Sample q={i<30?120:180,{i==25?101:i==27?MISS:i,600+i,i},0,0,0};
        add(&s,q);
    }
    assert(s.rate==30);
    int spikes=0,gaps=0,actual=0;
    for(unsigned i=s.count-60;i<s.count;i++){
        Sample v=s.ring[i%CAP];
        assert(v.clock==180-(s.count-i));
        if(v.flags!=HELD){
            assert(v.v[CO2]==(actual?600+actual:660));
            actual++;
            spikes+=v.v[PM]==101;
            gaps+=v.v[PM]==MISS;
        }
    }
    assert(actual==30&&spikes==1&&gaps==1);
    unsigned start=s.count;
    for(int i=1;i<=30;i++){
        Sample q={i<30?180:240,{i,600+i,i},0,0,0};
        add(&s,q);
    }
    assert(s.count==start+60);
    draw(&s);
    assert(s.columns[431].last==(28*2+29*2+30)*4);
    init(&s);
}
static void check_cadence(void){
    init(&s);s.clock_fixed=1;
    Sample q={86340,{10,600,4},0,0,0};
    for(int midnight=0;midnight<=1;midnight++){
        init(&s);s.clock_fixed=1;
        q.clock=midnight?86340:45240;
        add(&s,q);add(&s,q);
        q.clock=(q.clock+60)%86400;add(&s,q);
        assert(s.count==4&&s.ring[4].clock==q.clock);
        for(unsigned n=1;n<4;n++)assert((s.ring[n].clock+1)%86400==s.ring[n+1].clock);
        init(&s);s.clock_fixed=1;
        q.clock=midnight?86340:45240;
        add(&s,q);s.stale=1;q.v[PM]=MISS;add(&s,q);
        s.stale=0;q.v[PM]=10;q.clock=(q.clock+60)%86400;add(&s,q);
        assert(s.count==5&&s.ring[5].clock==q.clock&&s.ring[2].v[PM]==MISS);
        assert((s.ring[4].clock+1)%86400==s.ring[5].clock);
        for(unsigned n=1;n<4;n++)assert((s.ring[n].clock+1)%86400==s.ring[n+1].clock);
    }
    init(&s);s.clock_fixed=1;q.clock=86340;
    add(&s,q);
    for(unsigned m=0;m<1440;m++){
        q.clock=m*60;
        for(unsigned i=0;i<25+(m&1);i++)add(&s,q);
    }
    q.clock=0;add(&s,q);
    assert(s.count==86402);
    for(unsigned n=s.first;n<=s.count;n++)
        assert(s.ring[n%CAP].clock==(n-s.first)%86400);

    // A full ring survives a 600-second provisional outage corrected to
    // 500 real seconds. No forecast may overwrite its oldest observations.
    unsigned oldcount=s.count,first=s.first;
    s.fullclock=1;s.rate=25;s.minute=stamp(2026,1,1,12,0,0);
    s.ring[oldcount%CAP].clock=s.minute;
    s.stale=1;q.v[PM]=MISS;
    for(int i=0;i<250;i++)add(&s,q);
    assert(s.count==oldcount+600&&s.first==first);
    draw(&s);
    s.stale=0;q.clock=s.minute+500;q.v[PM]=10;add(&s,q);
    assert(s.count==oldcount+500&&s.first==first+500&&s.ring[s.first%CAP].v[PM]==10);
    // A provisional gap may move the end of a full day, not its cursor.
    s.history=1;s.cursor=s.count-500;
    unsigned cursor=s.cursor;
    s.stale=1;q.v[PM]=MISS;add(&s,q);
    s.stale=0;q.v[PM]=10;add(&s,q);
    assert(s.history&&s.cursor==cursor&&s.end==s.count);
    // A slower, uninterrupted minute cannot manufacture missing values.
    init(&s);s.clock_fixed=1;
    q.clock=0;add(&s,q);
    for(int m=1;m<=3;m++){
        q.clock=m*60;
        for(int i=0;i<(m==2?23:25);i++)add(&s,q);
    }
    for(unsigned n=1;n<=s.count;n++)assert(s.ring[n].v[PM]!=MISS);
    // A missing 26th poll is not evidence that a new minute has begun.
    init(&s);s.clock_fixed=1;
    q.clock=0;add(&s,q);
    for(int m=1;m<=2;m++){
        for(int i=0;i<(m==1?25:27);i++){
            s.stale=(i==25);q.clock=m*60;q.v[PM]=s.stale?MISS:12;
            add(&s,q);
        }
    }
    q.clock=180;add(&s,q);
    assert(s.count==122&&s.ring[120].v[PM]==MISS&&s.ring[121].v[PM]==12);
    for(unsigned n=2;n<=s.count;n++)assert(s.ring[n].clock==58+n);
    init(&s);s.clock_fixed=1;
    q.clock=60;q.v[PM]=90;
    for(int i=0;i<26;i++)add(&s,q);
    s.stale=1;q.v[PM]=MISS;add(&s,q);
    s.stale=0;q.clock=120;q.v[PM]=1;add(&s,q);
    Bucket *tail=&s.batches[s.count/SAMPLE_BATCH][PM];
    assert(tail->gap&&tail->last==PLOT_SCALE&&s.ring[s.count].flags==AFTER_GAP);
    init(&s);s.clock_fixed=1;
    q.clock=60;q.v[PM]=100;
    for(int i=0;i<25;i++)add(&s,q);
    s.stale=1;q.v[PM]=MISS;add(&s,q);
    s.stale=0;q.v[PM]=1;
    for(int i=0;i<2;i++){
        add(&s,q);
        tail=&s.batches[s.count/SAMPLE_BATCH][PM];
        assert(tail->gap&&tail->last==PLOT_SCALE);
        assert(s.ring[s.count-i].flags==AFTER_GAP);
    }
    // Periodic missed replies cannot accumulate drift over many minutes.
    for(int rate=23;rate<=30;rate++){
        init(&s);s.clock_fixed=1;
        s.stale=0;q.clock=0;add(&s,q);
        for(unsigned m=1;m<=90;m++){
            for(int i=0;i<rate;i++){
                s.stale=i==1||i==rate-1;
                q.clock=m*60;q.v[PM]=s.stale?MISS:12;
                add(&s,q);
                if(!i)assert(s.count==2+(m-1)*60);
            }
        }
        assert(s.rate==(unsigned)rate);
        assert(s.missed==1&&s.anchor<s.count);
        for(unsigned n=2;n<=s.anchor;n++)assert(s.ring[n].clock==58+n);
    }
    for(int slower=0;slower<=1;slower++){
        init(&s);s.clock_fixed=1;
        s.stale=0;q.clock=43140-60;add(&s,q);
        q.clock=43140;
        for(int i=0;i<(slower?30:23);i++)add(&s,q);
        q.clock=43200;q.v[PM]=17;add(&s,q);
        unsigned last=s.count;
        s.stale=1;q.v[PM]=q.v[CO2]=q.v[GAS]=MISS;
        for(int i=1;i<(slower?23:30)*5;i++)add(&s,q);
        s.stale=0;q.clock=43500;q.v[PM]=8;add(&s,q);
        // Even at opposite cadence extremes, bound the result to the
        // reported minute and keep the last known reading in its old slot.
        assert(s.count==last+300+(slower?0:59)&&s.ring[last].v[PM]==17);
        for(unsigned n=last+1;n<s.count;n++)assert(s.ring[n].v[PM]==MISS);
    }
    init(&s);s.clock_fixed=1;
    q.clock=60;q.v[PM]=17;
    for(int i=0;i<26;i++)add(&s,q);
    assert(s.ring[s.count].clock==119);
    unsigned last=s.count;
    s.stale=1;q.v[PM]=q.v[CO2]=q.v[GAS]=MISS;
    for(int i=0;i<30;i++)add(&s,q);
    assert(s.count==last+72&&s.anchor==last&&s.end==s.count);
    s.range_choice=s.window=0;draw(&s);
    for(int col=0;col<432;col++)assert(s.columns[col].first<0);
    init(&s);s.clock_fixed=1;q.v[PM]=17;
    for(int i=0;i<90;i++)add(&s,q);
    for(unsigned n=2;n<=s.count;n++)assert(s.ring[n].clock==s.ring[n-1].clock+1);
    q.clock=120;add(&s,q);
    assert(s.count==1&&s.ring[1].clock==120);
    init(&s);s.clock_fixed=1;q.clock=43200;
    for(int i=0;i<26;i++)add(&s,q);
    q.clock+=120;add(&s,q);
    assert(s.count==1&&s.ring[1].clock==43320);
    init(&s);s.clock_fixed=s.fullclock=1;q.clock=stamp(2026,1,1,1,1,1);
    for(int i=0;i<100;i++){q.v[PM]=i;add(&s,q);}
    assert(s.count>200&&s.ring[s.count].v[PM]==99);
    for(unsigned n=2;n<=s.count;n++)assert(s.ring[n].clock==s.ring[n-1].clock+1);
    q.clock++;add(&s,q);
    assert(s.count==2&&s.ring[2].clock==q.clock&&s.ring[1].clock==q.clock-1);
    for(unsigned missed=24;missed<=28;missed++){
        init(&s);s.clock_fixed=1;q.clock=43200;q.v[PM]=17;
        for(int i=0;i<25;i++)add(&s,q);
        s.stale=1;q.v[PM]=MISS;
        for(unsigned i=0;i<missed;i++)add(&s,q);
        s.stale=0;q.clock=43260;q.v[PM]=8;add(&s,q);
        unsigned held=missed==24?3:1;
        assert(s.ring[s.count].clock==43320-held);
        q.clock=43320;add(&s,q);
        for(unsigned n=s.count-60;n<s.count-held;n++)assert(s.ring[n].v[PM]==MISS);
        for(unsigned n=s.count-held;n<s.count;n++)assert(s.ring[n].v[PM]==8);
    }
    // A minute-only reply after a day must not resurrect old samples.
    init(&s);s.clock_fixed=1;q.clock=43200;q.v[PM]=17;add(&s,q);
    s.stale=1;q.v[PM]=MISS;
    for(int i=0;i<36124;i++)add(&s,q);
    s.stale=0;q.clock=43500;q.v[PM]=8;add(&s,q);
    assert(s.count==1&&s.ring[1].clock==43500&&s.ring[1].v[PM]==8);
    // A three-minute outage across midnight must not shift the last good poll.
    init(&s);s.clock_fixed=1;
    q.clock=86340;q.v[PM]=17;
    for(int i=0;i<25;i++)add(&s,q);
    assert(s.count==58&&s.ring[58].clock==86397);
    s.stale=1;q.v[PM]=q.v[CO2]=q.v[GAS]=MISS;
    for(int i=0;i<75;i++)add(&s,q);
    s.stale=0;q.clock=180;q.v[PM]=8;add(&s,q);
    assert(s.count==241&&s.ring[58].v[PM]==17);
    for(unsigned i=1;i<=241;i++){
        assert(s.ring[i].clock==(86339+i)%86400);
        if(i>60&&i<241)assert(s.ring[i].v[PM]==MISS);
    }
    init(&s);s.clock_fixed=s.fullclock=1;
    q.v[PM]=10;q.clock=stamp(2026,1,1,1,2,37);add(&s,q);
    q.v[PM]=20;q.clock+=2;add(&s,q);
    q.v[PM]=30;q.clock+=3;add(&s,q);
    Bucket*b=s.batches[0];
    assert(s.count==6&&!b[PM].gap&&b[PM].last==367);
    s.stale=1;q.v[PM]=MISS;q.clock++;add(&s,q);
    s.stale=0;q.v[PM]=3;q.clock+=3;add(&s,q);
    assert(b[PM].gap&&b[PM].last==60);
    unsigned start=s.count, stamp0=q.clock;
    s.stale=1;q.v[PM]=q.v[CO2]=q.v[GAS]=MISS;
    for(int i=0;i<50;i++){q.clock++;add(&s,q);}
    s.stale=0;q.clock=stamp0+120;q.v[PM]=12;add(&s,q);
    assert(s.count==start+120&&s.ring[start].v[PM]==3);
    for(unsigned n=start+1;n<s.count;n++)assert(s.ring[n].v[PM]==MISS);
    start=s.count;stamp0=q.clock;
    s.stale=1;q.v[PM]=q.v[CO2]=q.v[GAS]=MISS;
    for(int i=0;i<900;i++){q.clock++;add(&s,q);}
    s.stale=0;q.clock=stamp0+2703;q.v[PM]=7;add(&s,q);
    assert(s.count==start+2703&&s.ring[start].v[PM]==12&&!s.missed);
    for(unsigned n=start+1;n<s.count;n++)assert(s.ring[n].v[PM]==MISS);
    init(&s);
}
static void check_stalled_recovery(void){
    init(&s);s.clock_fixed=s.fullclock=1;
    Sample datedPoll={stamp(2026,1,1,12,0,0),{17,700,5},0,0,0};
    for(int i=0;i<100;i++){datedPoll.clock+=2;add(&s,datedPoll);}
    unsigned before=s.count;
    s.stale=1;datedPoll.v[PM]=MISS;add(&s,datedPoll);
    s.stale=0;datedPoll.v[PM]=8;add(&s,datedPoll);
    datedPoll.clock++;add(&s,datedPoll);
    assert(s.count==before+1&&s.ring[1].v[PM]==17);
    for(int dated=0;dated<=1;dated++){
        init(&s);s.clock_fixed=1;s.fullclock=dated;
        Sample q={dated?stamp(2026,1,1,12,0,0):43200,{17,700,5},0,0,0};
        add(&s,q);
        s.stale=1;q.v[PM]=MISS;
        for(int i=0;i<(dated?30:60);i++)add(&s,q);
        unsigned provisional=s.count;
        s.stale=0;q.v[PM]=8;add(&s,q);add(&s,q);
        assert(s.count>provisional&&s.ring[1].v[PM]==17);
        for(unsigned n=4;n<=provisional;n++)assert(s.ring[n].v[PM]==MISS);
    }
    for(int missing=1;missing<=20;missing++){
        init(&s);s.clock_fixed=s.fullclock=1;
        Sample q={stamp(2026,1,1,12,0,0),{60,700,5},0,0,0};
        for(int i=0;i<10;i++){q.clock++;add(&s,q);}
        s.stale=1;q.v[PM]=MISS;
        for(int i=0;i<missing;i++)add(&s,q);
        s.stale=0;q.v[PM]=1;add(&s,q);
        q.clock++;add(&s,q);
        Bucket *b=&s.batches[0][PM];
        assert(s.count==11&&b->last==PLOT_SCALE&&b->gap);
    }
    for(int delta=1;delta<=6;delta++){
        init(&s);s.clock_fixed=s.fullclock=1;
        Sample q={stamp(2026,1,1,12,0,0),{11,700,5},0,0,0};
        add(&s,q);q.v[PM]=22;add(&s,q);q.v[PM]=123;add(&s,q);
        q.clock+=delta;q.v[PM]=33;add(&s,q);
        assert(s.count==(unsigned)delta+1&&s.ring[1].v[PM]==123&&s.ring[s.count].v[PM]==33);
        assert(s.batches[0][PM].raw_peak==123&&s.batches[0][PM].peak_at==1);
    }
    for(int repeats=2;repeats<=100;repeats++){
        init(&s);s.clock_fixed=s.fullclock=1;
        Sample q={stamp(2026,1,1,12,0,0),{17,700,5},0,0,0};
        for(int i=0;i<120;i++){q.clock++;add(&s,q);}
        for(int i=0;i<repeats;i++)add(&s,q);
        q.clock++;q.v[PM]=8;add(&s,q);
        assert(s.count==121&&s.ring[1].v[PM]==17&&s.ring[121].clock==q.clock);
        assert(s.ring[121].v[PM]==8&&s.end==121);
    }
    for(unsigned rate=28;rate<=60;rate++){
        init(&s);s.clock_fixed=1;
        Sample q={0,{17,700,5},0,0,0};
        for(unsigned m=0;m<64;m++){
            q.clock=m*60;
            s.stale=m==60||m==61;
            for(unsigned i=0;i<(m<59?25:m==59?26:rate);i++){
                q.v[PM]=s.stale?MISS:m>=62?100+i:17;
                add(&s,q);
            }
        }
        unsigned origin=s.ring[1].clock;
        assert(s.count+origin==3840&&s.ring[1].v[PM]==17);
        for(unsigned n=3601-origin;n<=3720-origin;n++)assert(s.ring[n].v[PM]==MISS);
        unsigned seen=0;
        for(unsigned n=3721-origin;n<=3780-origin;n++){
            Sample v=s.ring[n];
            if(v.v[PM]!=MISS&&v.flags!=HELD)assert(v.v[PM]==100+seen++);
        }
        assert(seen==rate);
    }
    for(unsigned missing=26;missing<=58;missing++){
        init(&s);s.clock_fixed=1;
        Sample q={0,{17,700,5},0,0,0};
        for(int m=0;m<60;m++){
            q.clock=m*60;
            for(int i=0;i<23;i++)add(&s,q);
        }
        q.clock=3600;add(&s,q);
        unsigned anchor=s.count;
        s.stale=1;q.v[PM]=MISS;
        for(unsigned i=0;i<missing;i++)add(&s,q);
        s.stale=0;q.v[PM]=8;add(&s,q);
        q.clock=3660;add(&s,q);
        assert(s.count==anchor+60&&s.ring[anchor].v[PM]==17);
        assert(s.ring[anchor+58].v[PM]==MISS&&s.ring[anchor+59].v[PM]==8);
    }
    init(&s);s.clock_fixed=1;
    Sample sample={0,{1,700,5},0,0,0};
    for(unsigned m=0;m<60;m++){
        sample.clock=m*60;
        for(int i=0;i<25;i++)add(&s,sample);
    }
    sample.clock=3600;add(&s,sample);
    unsigned start=s.count;
    s.stale=1;sample.v[PM]=MISS;
    for(int i=0;i<25;i++)add(&s,sample);
    s.stale=0;sample.v[PM]=8;
    for(int i=0;i<4;i++)add(&s,sample);
    sample.clock=3660;add(&s,sample);
    assert(s.count==start+60&&s.rate==30&&s.ring[start].v[PM]==1);
    for(int wrap=0;wrap<=1;wrap++){
        init(&s);
        Sample q={0,{1,700,5},0,0,0};
        if(wrap)for(int i=0;i<CAP-60;i++)add(&s,q);
        s.clock_fixed=1;s.rate=25;
        for(int i=0;i<26;i++){q.v[PM]=i;add(&s,q);}
        s.cursor=s.end;s.history=1;
        q.v[PM]=26;add(&s,q);
        assert(s.ring[s.cursor%CAP].v[PM]==25&&s.cursor==s.count-1);
    }
}
static void check_jumps(void){
    for(int dated=0;dated<=1;dated++){
        for(int back=0;back<=1;back++){
            init(&s);s.clock_fixed=1;s.fullclock=dated;
            Sample q={dated?stamp(2026,3,29,1,59,57):7140,{40,850,12},3,12,0};
            if(back)q.clock+=3600;
            add(&s,q);
            s.history=s.cursor=s.dragging=1;
            q.clock+=dated?3:60;
            q.clock+=back?-3600:3600;
            q.v[PM]=5;
            add(&s,q);
            assert(s.count==1&&s.end==1&&s.first==1&&s.ring[1].clock==q.clock);
            assert(!s.history&&!s.cursor&&!s.dragging&&s.batches[0][PM].last==5*PLOT_SCALE);
            if(!dated){
                q.clock+=60;q.v[PM]=1;add(&s,q);
                assert(s.count==2&&s.ring[1].clock+1==q.clock);
                assert(s.batches[0][PM].last==3*PLOT_SCALE);
            }
        }
    }
}
static void check_gap_column(void){
    init(&s);s.range_choice=s.window=4;
    for(int i=0;i<=200;i++){
        Sample q={i,{1,700,i<70?1:i<100?MISS:11},0,0,0};
        add(&s,q);
    }
    draw(&s);
    assert(s.columns[430].gap&&s.columns[430].low==PLOT_SCALE&&s.columns[430].high==11*PLOT_SCALE);
    for(int y=394;y<=396;y++)assert(pixel(484,y)!=0xffdc79&&pixel(484,y)!=0x69f7b7);
    init(&s);
}
static void check_axes(void){
    const int steps[]={15,300,600,3600,14400};
    const int span[]={60,900,3600,21600,86400};
    // A real-world 02:28 end time, a brief 24 reading and a sustained 15.
    unsigned start=stamp(2026,12,20,2,28,0);
    s.battery=4;s.wifi=2;
    for(int i=0;i<CAP;i++){
        Sample q={start+i,{15,721,7},9,19,0};
        if(i==43200)q.v[PM]=24;
        add(&s,q);
    }
    draw(&s);
    assert(pixel(485,175-15*118/18)==0xffdc79);
    assert(pixel(54+431/2,51)==0xff586d);
    assert(s.ring[43201].v[PM]==24);

    for(int dx=-3;dx<=3;dx++){
        tap(54+431/2+dx,54);assert(s.cursor==43201);
        tap(225,23);
    }
    s.range_choice=s.window=0;s.history=1;s.end=43231;
    // The same spike in a close view of 61 samples.
    draw(&s);tap(54+431/2,51);assert(s.cursor==43201);
    tap(225,23);
    for(int w=0;w<5;w++){
        s.range_choice=s.window=w;
        for(int t=0;t<3;t++){
            int seconds=t==0?8880:t==1?0:steps[w]-1;
            s.ring[s.end%CAP].clock=seconds;
            draw(&s);
            for(int x=54;x<=485;x++){
                unsigned expected=0x111037;
                for(int ago=seconds%steps[w];ago<=span[w];ago+=steps[w])
                    if(x==54+(span[w]-ago)*431/span[w])
                        expected=(seconds+86400-ago)%86400?0x353668:0x817bb8;
                for(int r=0;r<3;r++){
                    unsigned c=pixel(x,57+144*r);
                    if(r==PM&&w==4&&x==54+431/2)continue; // spike covers this grid pixel
                    if(expected==0x111037)assert(c!=0x353668&&c!=0x817bb8);
                    else assert(c==expected);
                }
            }
        }
    }
    // A different peak distribution in scrollback, plus a missing sample.
    s.range_choice=s.window=1;s.history=1;s.end=43251;
    draw(&s);
    assert(pixel(485,175-15*118/18)==0xffdc79);
    s.history=0;s.end=s.count;
    for(int i=0;i<11;i++){
        Sample q={start+CAP+i,{i?300:MISS,721,7},10,19,0};
        add(&s,q);
    }
    draw(&s);
    assert(pixel(485,175-300*118/350)==0xff586d);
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
static void check_density(int preview){
    const int pm[]={5,15,50},co2[]={500,1000,2000};
    int previous=0;
    for(int i=0;i<3;i++){
        Sample q=s.ring[s.end%CAP];
        q.v[PM]=pm[i];q.v[CO2]=co2[i];
        q.fine=q.coarse=MISS;
        replace_latest(&s,q);
        for(int j=0;j<90;j++)advance_motion(&s,5);
        draw(&s);
        // Count changed background pixels away from the title, gauge and digits.
        int particles=0;
        for(int y=47+42;y<47+130;y++)for(int x=704;x<783;x++)
            if(pixel(x,y)!=s.tiles[PM][(y-47)/3][(x-500)/3])particles++;
        assert(particles>previous*2);
        previous=particles;
        const u8*strip=draw_strip(&s);
        for(int y=0;y<2*144;y++)
            assert(!memcmp(strip+HEADER+(STRIP_H-1-y)*STRIP_W*3,
                s.bmp+HEADER+((H-1-STRIP_Y-y)*W+STRIP_X)*3,STRIP_W*3));
        if(!preview)continue;
        char path[80];
        snprintf(path,sizeof(path),"dashboard/build/density-%d.bmp",i);
        save(path);
    }
}
static void demo(void){
    s.battery=4;s.wifi=2;
    static const int key[][3]={
        {8,760,3},{13,831,4},{8,630,3},{22,580,3},{7,607,4},{24,770,7},
        {51,914,4},{15,835,6},{7,647,4},{6,779,3},{5,1090,2},{6,1570,3},
        {4,1210,3},{4,796,2},{5,566,2},{5,635,2},{14,793,3},{21,909,4},
        {11,1020,7},{7,910,5},{4,948,12},
    };
    unsigned start=stamp(2026,12,20,2,28,0);
    for(unsigned i=0;i<CAP;i++){
        unsigned part=i/4320, frac=i%4320;
        Sample q={start+i,{0,0,0},3,8,0};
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
    tap(26,22);draw(&s);save("dashboard/build/wifi-status.bmp");
    tap(480,316);draw(&s);save("dashboard/build/wifi-setup.bmp");
    tap(217,318);
    // An isolated peak in a day's worth of otherwise moderate PM readings.
    for(unsigned i=0;i<CAP;i++){
        Sample q=s.ring[(s.first)%CAP];
        q.clock+=86400;
        q.v[PM]=6+q.v[PM]/4;
        if(q.v[PM]>15)q.v[PM]=15;
        if(i==20300)q.v[PM]=24;
        if(i>82000)q.v[PM]=12+(i-82000)/1200;
        q.fine=6;q.coarse=q.v[PM]+4;
        add(&s,q);
    }
    for(int i=0;i<80;i++)advance_motion(&s,5);
    draw(&s);save("dashboard/build/pm-spike.bmp");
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
    init(&s);s.clock_fixed=1;
    add(&s,a);p[20]=31;
    assert(!decode(&a,p,26,&radio,&s.fullclock)&&!s.fullclock);
    s.stale=1;a.v[PM]=MISS;add(&s,a);
    s.stale=0;p[20]=0x72;
    assert(decode(&a,p,26,&radio,&s.fullclock));add(&s,a);
    assert(s.count==5&&s.ring[1].v[PM]==16&&s.ring[3].v[PM]==MISS);
    p[23]=0x9a;p[7]=0xa5;p[21]=21;p[22]=12;
    assert(decode(&a,p,26,&radio,&dated)&&dated);
    assert(a.clock==stamp(2026,12,21,18,42,37)&&a.fine==15&&a.coarse==24);
    p[22]=13;
    assert(!decode(&a,p,26,&radio,&dated)&&dated);
    p[22]=12;
    p[21]|=128;p[22]|=128;p[7]|=64;
    assert(decode(&a,p,26,&radio,&dated)&&dated);
    assert(a.v[CO2]==MISS&&a.v[PM]==MISS&&a.v[GAS]==MISS&&a.fine==MISS&&a.coarse==MISS);
    assert(stamp(2024,2,29,23,59,59)+1==stamp(2024,3,1,0,0,0));
    assert(!stamp(2026,2,29,0,0,0)&&!stamp(2100,1,1,0,0,0));
    assert(stamp(2020,1,1,0,0,0)==631152000u);
    check_auto_range();check_clipped();check_averages();check_cadence();check_stalled_recovery();check_jumps();
    u8 *assets=argc>1&&strcmp(argv[1],"-")?load(argv[1]):NULL;
    init(&s);if(assets)artwork_attach(&s,assets);
    check_gap_column();check_axes();
    check_density(0);
    init(&s);if(assets)artwork_attach(&s,assets);
    check_scale_and_motion(argc>2);
    init(&s);if(assets)artwork_attach(&s,assets);
    draw(&s);
    assert(!memcmp(s.bmp,"BM",2));
    tap(26,22);assert(s.popup==1);
    tap(480,316);assert(!s.pair&&s.popup==2);
    tap(217,318);assert(!s.pair&&!s.popup);
    tap(26,22);tap(480,316);tap(670,319);assert(s.popup==2&&!s.pair);
    tap(480,316);assert(s.popup==3&&s.pair);
    s.pair=0;tap(480,316);assert(!s.pair);
    tap(217,318);assert(!s.popup);
    s.preview=1;tap(26,22);tap(480,316);assert(s.popup==1&&!s.pair);
    tap(217,318);s.preview=0;
    s.clock_valid=1;
    for(int state=0;state<16;state++){
        s.wifi=state;draw(&s);
        assert((pixel(28,30)==0x69f7b7)==(state==2||state==6));
    }
    for(int n=0;n<8;n++){
        s.battery=n;draw(&s);
        for(int i=0;i<5;i++)
            assert((pixel(647+6*i,17)!=0x121231)==(n<=5&&i<n));
    }
    s.battery=5;
    s.wifi=2;s.stale=1;draw(&s);assert(pixel(28,30)!=0x69f7b7);
    assert(pixel(647,17)==0x121231&&pixel(655,20)!=0x121231);
    s.stale=s.wifi=s.clock_valid=0;
    for(unsigned i=0;i<CAP;i++){
        Sample q={stamp(2026,12,21,0,0,0)+i,{15+i%3,810+i%25,4},11,22,0};
        if(i==28200)q.v[GAS]=305;
        if(i==1210)q.v[PM]=MISS;
        add(&s,q);
    }
    assert(s.first==1&&s.end==CAP);
    draw(&s);assert(s.window==4);
    unsigned peak=0,gap=0;
    for(unsigned i=0;i<432;i++)peak|=s.columns[i].high==(305+4*4)*4;
    assert(peak);
    assert(s.batches[(1211/SAMPLE_BATCH)%SAMPLE_BATCHES][PM].gap);
    Sample newest=s.ring[s.count%CAP];
    newest.v[GAS]=990;replace_latest(&s,newest);draw(&s);
    assert(s.columns[431].high==(990+4*4)*4);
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
    Sample edge={stamp(2099,12,31,23,59,59),{65534,4999,16383},65534,65534,0};
    add(&s,edge);draw(&s);
    for(int i=0;i<5;i++){
        tap(730,22);tap(735,65+40*i);assert((int)s.window==i);
        draw(&s);advance_motion(&s,5);draw_motion(&s);
    }
    if(argc>2){
        init(&s);if(assets)artwork_attach(&s,assets);
        demo();
        check_density(1);
    }
    free(assets);
    printf("Stock/extended status, clock, pairing, charts, scrollback and rendering passed. Screen bytes %zu\n",sizeof(s));
}
