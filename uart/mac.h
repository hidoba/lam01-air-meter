/* RFC 7693 BLAKE2s, specialized to a 32-byte key, 32-byte tag and
 * nonempty whole blocks. Words are little endian on the ARM926. */
#include <stdint.h>
typedef uint8_t u8;
typedef uint32_t u32;
static u32 rot(u32 a,int n){return (a>>n)|(a<<(32-n));}
static void g(u32 *v,int a,int b,int c,int d,u32 x,u32 y){
    v[a]+=v[b]+x; v[d]=rot(v[d]^v[a],16);
    v[c]+=v[d]; v[b]=rot(v[b]^v[c],12);
    v[a]+=v[b]+y; v[d]=rot(v[d]^v[a],8);
    v[c]+=v[d]; v[b]=rot(v[b]^v[c],7);
}
static void mac(u32 *out,const u8 *key,const u8 *src,unsigned n){
    static const u32 iv[8]={0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,
                            0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19};
    static const u8 s[10][16]={
        {0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15},
        {14,10,4,8,9,15,13,6,1,12,0,2,11,7,5,3},
        {11,8,12,0,5,2,15,13,10,14,3,6,7,1,9,4},
        {7,9,3,1,13,12,11,14,2,6,5,10,4,0,15,8},
        {9,0,5,7,2,4,10,15,14,1,11,12,6,8,3,13},
        {2,12,6,10,0,11,8,3,4,13,7,5,15,14,1,9},
        {12,5,1,15,14,13,4,10,0,7,6,3,9,2,8,11},
        {13,11,7,14,12,1,3,9,5,0,15,4,8,6,2,10},
        {6,15,14,9,11,3,0,8,12,2,13,7,1,4,10,5},
        {10,2,8,4,7,6,1,5,15,11,9,14,3,12,13,0}
    };
    for(int i=0;i<8;i++)out[i]=iv[i];
    out[0]^=0x01012020;
    for(unsigned off=0;off<=n;off+=64){
        u32 v[16],m[16];
        for(int i=0;i<8;i++){v[i]=out[i];v[i+8]=iv[i];}
        for(int i=0;i<16;i++){
            const u8 *p=off?src+off-64: key;
            m[i]=0;
            if(off||i<8)for(int j=3;j>=0;j--)m[i]=m[i]*256+p[4*i+j];
        }
        v[12]^=off+64;
        if(off==n)v[14]=~v[14];
        for(int r=0;r<10;r++)for(int j=0;j<8;j++){
            int i=j&3,d=j>>2;
            g(v,i,4+((i+d)&3),8+((i+2*d)&3),12+((i+3*d)&3),
              m[s[r][2*j]],m[s[r][2*j+1]]);
        }
        for(int i=0;i<8;i++)out[i]^=v[i]^v[i+8];
    }
}
