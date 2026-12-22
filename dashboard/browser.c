#include "ui.h"
static Screen ui;
void start(void){init(&ui);ui.preview=1;ui.wifi=2;ui.battery=4;}
void sample(unsigned elapsed,int p,int c,int g,int f,int large){
    Sample q={elapsed,{p,c,g},f,large,0};add(&ui,q);
}
void event(int type,int x,int y){gesture(&ui,type,x,y);}
u8 *render(void){draw(&ui);return ui.bmp+HEADER;}
u8 *animate(void){advance_motion(&ui,5);draw_motion(&ui);return ui.bmp+HEADER;}
int state(int what){return what==0?ui.count:what==1?ui.end:what==2?ui.cursor:what==3?ui.history:what==4?ui.window:ui.popup;}
