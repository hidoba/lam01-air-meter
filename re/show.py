import sys
a=open('re/local/'+sys.argv[1]+'.asm').read().splitlines()
for r in sys.argv[2:]:
 l,h=map(lambda x:int(x,16),r.split('-'))
 z=[s for s in a if l<=int(s.split()[0],16)<=h]
 for i in range(0,len(z),5):
    print(z[i].split()[0], ' '.join(s.split(' ',1)[1].replace('=20000','=s').replace('=4000','=u').replace('=4800','=g')+';' for s in z[i:i+5]))
