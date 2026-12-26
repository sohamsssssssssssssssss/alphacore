# Registry #18: calibration code and raw output (synthetic data only, 24 Dec 2026)

Record behind section 12 of [the protocol](../LOW_VOL_PIT_PROTOCOL.md).

## Rule, written before the run
```
2026-12-23T19:00:49Z
Calibration rule for #18, written before the run below. Synthetic data only.
Cases: the same 10 zero-gain cases as before, 10,000 experiments each, new seed. 107 months, 10,000 resamples, mean block 3.
Bar (unchanged): share of experiments whose lower bound is above 0 must be <= 3.5% in EVERY case.
Methods: P95 = percentile 95% (current). S95 = symmetric studentized 95% (delta-method error, Bartlett lag 3). P98 = percentile 98%.
Choice: if P95 meets the bar in all 10, keep it. Otherwise, among methods that meet it in all 10, take the highest mean pass rate
over the 4 gain cases (4,000 experiments each); within 1 point, take the simpler (P98 before S95).
If none meets it: no confirmatory wording at all; #18 is labelled exploratory and the table is published.
No other method, block length or level is tried.
```

## n2.c (gcc -O3 -march=native -ffast-math n2.c -o n2 -lm; xargs -P 2 -L 1 ./n2 < jobs2)
```c
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include <stdint.h>
#define T 107
#define B 10000
#define L 3
static uint64_t s[2];
static inline uint64_t nx(){uint64_t a=s[0],b=s[1];s[0]=b;a^=a<<23;s[1]=a^b^(a>>17)^(b>>26);return s[1]+b;}
static double U(){return ((nx()>>11)+0.5)/9007199254740992.0;}
static double N(){return sqrt(-2*log(U()))*cos(6.283185307179586*U());}
static double t6(double z,double c){return z*sqrt(4.0/6)/sqrt(c/6);}
static double chi6(){return -2*log(U()*U()*U());}
static int cmp(const void*a,const void*b){float x=*(float*)a,y=*(float*)b;return (x>y)-(x<y);}
static inline float stat(const float*restrict x,const float*restrict y,float*se){ // monthly Sharpe gap and its HAC error
 float a=0,aa=0,e=0,ee=0;for(int t=0;t<T;t++){a+=x[t];aa+=x[t]*x[t];e+=y[t];ee+=y[t]*y[t];}
 a/=T;e/=T;float ix=1/sqrtf(aa/T-a*a),iy=1/sqrtf(ee/T-e*e),sx=a*ix,sy=e*iy;float z[T];
 for(int t=0;t<T;t++){float u=(x[t]-a)*ix,w=(y[t]-e)*iy;z[t]=u-.5f*sx*(u*u-1)-w+.5f*sy*(w*w-1);}
 float v=0;for(int t=0;t<T;t++)v+=z[t]*z[t];
 for(int l=1;l<=L;l++){float g=0;for(int t=l;t<T;t++)g+=z[t]*z[t-l];v+=2*(1-(float)l/(L+1))*g;}
 *se=sqrtf(v)/T;return sx-sy;}
int main(int c,char**v){
 double sb=atof(v[1]),vp=atof(v[2]),vb=atof(v[3]),beta=atof(v[4]),d=atof(v[5]),al=atof(v[6]),be=atof(v[7]),phi=atof(v[8]);int sep=atoi(v[9]),S=atoi(v[10]);
 s[0]=0x9E3779B97F4A7C15ULL;s[1]=(uint64_t)atoi(v[11])*104729+2026;for(int i=0;i<50;i++)nx();
 double rho=beta*vb/vp,k=sqrt(12.0);int p95=0,p98=0,st=0,n95=0,nst=0;static float D[B],Q[B];
 for(int q=0;q<S;q++){
  float x[T],y[T],X[T],Y[T];double h1=1,h2=1,ax=0,ay=0;
  for(int t=-200;t<T;t++){double c1=chi6(),e1=t6(N(),c1),e2=t6(N(),sep?chi6():c1),g=sqrt(h1)*e1,u=sqrt(sep?h2:h1)*e2;
   double zp=rho*g+sqrt(1-rho*rho)*u;h1=1-al-be+al*g*g+be*h1;h2=1-al-be+al*u*u+be*h2;
   ax=phi*ax+sqrt(1-phi*phi)*zp;ay=phi*ay+sqrt(1-phi*phi)*g;if(t>=0){x[t]=(sb+d)/k+ax;y[t]=sb/k+ay;}}
  float s0,d0=stat(x,y,&s0);
  for(int b=0;b<B;b++){int i=0;for(int t=0;t<T;t++){uint64_t r=nx();if(t==0||(uint32_t)r<1431655765u)i=(int)(((r>>32)*T)>>32);else if(++i==T)i=0;X[t]=x[i];Y[t]=y[i];}
   float se;D[b]=stat(X,Y,&se);Q[b]=fabsf(D[b]-d0)/se;}
  qsort(D,B,sizeof(float),cmp);qsort(Q,B,sizeof(float),cmp);
  p95+=D[249]>0;n95+=D[9750]<0;p98+=D[99]>0;float w=Q[9499]*s0;st+=d0-w>0;nst+=d0+w<0;}
 printf("rho=%.2f d=%.2f garch=(%.2f,%.2f) ar=%.1f sep=%d S=%d | P95 %.2f%% (neg %.2f%%) | S95 %.2f%% (neg %.2f%%) | P98 %.2f%%\n",rho,d,al,be,phi,sep,S,100.*p95/S,100.*n95/S,100.*st/S,100.*nst/S,100.*p98/S);}
```

## jobs2
```
.46 .1847 .2984 .59 0 .25 .70 0.1 1 10000 77
.46 .1847 .2984 .59 0 .25 .70 0 1 10000 77
.46 .1847 .2984 .59 0 .25 .70 0 0 10000 77
.46 .1847 .2984 .59 0 .10 .85 0 0 10000 77
.46 .1847 .2984 .59 0 0 0 0 0 10000 77
.46 .1847 .2984 .59 .15 .10 .85 0 1 4000 78
.46 .1847 .2984 .59 .26 .10 .85 0 1 4000 78
.24 .1784 .2914 .51 0 .25 .70 0.1 1 10000 77
.24 .1784 .2914 .51 0 .25 .70 0 1 10000 77
.24 .1784 .2914 .51 0 .25 .70 0 0 10000 77
.24 .1784 .2914 .51 0 .10 .85 0 0 10000 77
.24 .1784 .2914 .51 0 0 0 0 0 10000 77
.24 .1784 .2914 .51 .15 .10 .85 0 1 4000 78
.24 .1784 .2914 .51 .26 .10 .85 0 1 4000 78
```

## Output
```
rho=0.95 d=0.00 garch=(0.25,0.70) ar=0.0 sep=1 S=10000 | P95 3.27% (neg 3.46%) | S95 2.54% (neg 2.12%) | P98 1.55%
rho=0.95 d=0.00 garch=(0.25,0.70) ar=0.1 sep=1 S=10000 | P95 3.71% (neg 4.03%) | S95 2.51% (neg 2.16%) | P98 1.77%
rho=0.95 d=0.00 garch=(0.25,0.70) ar=0.0 sep=0 S=10000 | P95 2.90% (neg 3.51%) | S95 2.65% (neg 3.09%) | P98 1.28%
rho=0.95 d=0.00 garch=(0.10,0.85) ar=0.0 sep=0 S=10000 | P95 2.97% (neg 3.35%) | S95 2.58% (neg 3.00%) | P98 1.34%
rho=0.95 d=0.15 garch=(0.10,0.85) ar=0.0 sep=1 S=4000 | P95 36.05% (neg 0.05%) | S95 33.65% (neg 0.03%) | P98 26.20%
rho=0.95 d=0.26 garch=(0.10,0.85) ar=0.0 sep=1 S=4000 | P95 73.28% (neg 0.00%) | S95 70.73% (neg 0.00%) | P98 62.53%
rho=0.95 d=0.00 garch=(0.00,0.00) ar=0.0 sep=0 S=10000 | P95 2.97% (neg 3.21%) | S95 2.66% (neg 2.76%) | P98 1.42%
rho=0.83 d=0.00 garch=(0.25,0.70) ar=0.1 sep=1 S=10000 | P95 3.92% (neg 3.69%) | S95 2.75% (neg 2.41%) | P98 1.74%
rho=0.83 d=0.00 garch=(0.25,0.70) ar=0.0 sep=1 S=10000 | P95 3.31% (neg 3.18%) | S95 2.65% (neg 2.38%) | P98 1.50%
rho=0.83 d=0.00 garch=(0.25,0.70) ar=0.0 sep=0 S=10000 | P95 2.89% (neg 3.46%) | S95 2.65% (neg 3.05%) | P98 1.29%
rho=0.83 d=0.00 garch=(0.10,0.85) ar=0.0 sep=0 S=10000 | P95 2.93% (neg 3.25%) | S95 2.53% (neg 2.93%) | P98 1.33%
rho=0.83 d=0.15 garch=(0.10,0.85) ar=0.0 sep=1 S=4000 | P95 16.05% (neg 0.33%) | S95 14.33% (neg 0.20%) | P98 9.85%
rho=0.83 d=0.26 garch=(0.10,0.85) ar=0.0 sep=1 S=4000 | P95 32.73% (neg 0.08%) | S95 30.43% (neg 0.05%) | P98 22.98%
rho=0.83 d=0.00 garch=(0.00,0.00) ar=0.0 sep=0 S=10000 | P95 3.08% (neg 3.12%) | S95 2.76% (neg 2.69%) | P98 1.45%
2026-12-23T19:13:25Z
```

## Independent check, indep2.py (argument: seed 11 to 18)
```python
# From the protocol text only (section 7), numpy, not the C code. Worst case: corr 0.83, GARCH(.25,.70) separate, AR 0.1, no true gain.
import numpy as np
g=np.random.default_rng(int(__import__("sys").argv[1]));T=107;B=2000;S=2500
def st(x,y):
    sx=x.std(-1,keepdims=True);sy=y.std(-1,keepdims=True);u=(x-x.mean(-1,keepdims=True))/sx;w=(y-y.mean(-1,keepdims=True))/sy
    Sx=x.mean(-1,keepdims=True)/sx;Sy=y.mean(-1,keepdims=True)/sy
    p=u-.5*Sx*(u*u-1)-w+.5*Sy*(w*w-1);V=(p*p).mean(-1)
    for l in(1,2,3):V=V+2*(1-l/4)*(p[...,l:]*p[...,:-l]).sum(-1)/T
    return (Sx-Sy)[...,0],np.sqrt(V/T)
n=T+200;a,b,ph=.25,.70,.1;rho=.51*.2914/.1784
def garch():
    z=g.standard_t(6,(S,n))*np.sqrt(4/6);h=np.ones(S);o=np.empty((S,n))
    for t in range(n):o[:,t]=np.sqrt(h)*z[:,t];h=1-a-b+a*o[:,t]**2+b*h
    return o
m=garch();e=garch();P=rho*m+np.sqrt(1-rho**2)*e
def ar(v):
    o=np.zeros_like(v);c=np.zeros(S)
    for t in range(n):c=ph*c+np.sqrt(1-ph**2)*v[:,t];o[:,t]=c
    return o[:,-T:]
X=ar(P)+.24/12**.5;Y=ar(m)+.24/12**.5
s95=p95=0;t=np.arange(T);D=[];E=[]
for i in range(S):
    new=g.random((B,T))<1/3;new[:,0]=1;s0=g.integers(0,T,(B,T));last=np.maximum.accumulate(np.where(new,t,0),1)
    I=(np.take_along_axis(s0,last,1)+t-last)%T
    d,se=st(X[i],Y[i]);ds,ss=st(X[i][I],Y[i][I]);c=np.sort(abs(ds-d)/ss)[int(.95*B)-1]
    s95+=d-c*se>0;p95+=np.percentile(ds,2.5)>0;D.append(d);E.append(se)
print(s95,p95,S,np.std(D),np.mean(E))
```

## Its output (studentized passes, percentile passes, experiments, true sd, mean se)
```
67 98 2500 0.07007656315139722 0.0602737667929276
71 98 2500 0.07061496116075966 0.060152444984536625
60 98 2500 0.07003525391712469 0.0602065087341389
48 68 2500 0.06854481101393876 0.05980509876639443
82 113 2500 0.07111698859838896 0.05985257741765695
85 113 2500 0.06965276789226091 0.06007236431781896
68 95 2500 0.07022588760517126 0.06065079593943515
66 97 2500 0.07041856646025517 0.06016192936763682
```
