/* Standalone STM32 filter. The caller has already checked framing and sum.
 * Validate the entire 1006 payload before the factory handler stages it. */
int valid_time(const unsigned char *frame){
    static const unsigned char days[]={31,28,31,30,31,30,31,31,30,31,30,31};
    if(frame[8]!=8 || frame[9] || frame[10] || frame[11])return 0;
    const unsigned char *p=frame+12;
    unsigned year=p[0]+256u*p[1], month=p[7], day=p[6];
    return year>=2000 && year<=2099 && p[2]<=59 && p[3]<=59 && p[4]<=23 &&
           p[5]>=1 && p[5]<=7 && month>=1 && month<=12 && day>=1 &&
           day<=days[month-1]+(unsigned)(month==2 && year%4==0);
}
