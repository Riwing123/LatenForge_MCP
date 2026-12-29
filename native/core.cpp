// PhotoCore: document-space CPU compositor; the input is RGB16 encoded sRGB.
// Every tile uses the full source dimensions. No cumulative resampling.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>
#ifdef _WIN32
#define PC extern "C" __declspec(dllexport)
#else
#define PC extern "C" __attribute__((visibility("default")))
#endif
using U=uint16_t;
static inline float unit(float x){return std::clamp(x,0.f,1.f);}
static inline U quant(float x){return U(unit(x)*65535.f+0.5f);}
#include "motion.h"
static_assert(sizeof(Handle)==10*sizeof(float));

PC void render16(const U* src,int w,int h,int x0,int y0,int tw,int th,
                 const float* p,const Handle* pts,int base,int moving,int count,const U* gate,const float* field,int fx,int fy,int fw,int fh,const U* mask,U* dst){
  // Exposure, contrast, light/high, dark/shadow, saturation, warmth, tint,
  // fade, vignette, local exposure, local saturation.
  const float gain=std::exp2(p[0]/2.2f), contrast=1+p[1]*.009f;
  const float local=std::exp2(p[9]/2.2f)-1.f;
  const float temp[]={1+p[5]*.003f,1-p[6]*.002f,1-p[5]*.003f};
  #pragma omp parallel for num_threads(6) schedule(static)
  for(int row=0;row<th;row++){
    int y=row+y0;
    for(int i=0;i<tw;i++){
      int x=i+x0;
      const int j=row*tw+i;
      float a[3];
      if(!count && !field){
        const U* s=src+3*(y*w+x);
        for(int k=0;k<3;k++) a[k]=s[k]*(1.f/65535.f);
      }else{
        float u,v;
        source_position(x,y,j,pts,base,moving,count,gate,field,fx,fy,fw,fh,&u,&v);
        u=std::clamp(u,0.f,float(w-1));v=std::clamp(v,0.f,float(h-1));
        const int ix=int(u),iy=int(v);
        float tx=u-ix,ty=v-iy;
        const U *s=src+3*(iy*w+ix), *b=s+(iy+1<h ? 3*w:0);
        const int off=ix+1<w?3:0;
        for(int k=0;k<3;k++) a[k]=std::lerp(std::lerp(float(s[k]),float(s[k+off]),tx),
          std::lerp(float(b[k]),float(b[k+off]),tx),ty)*(1.f/65535.f);
      }
      float m=mask ? mask[j]*(1.f/65535.f):0.f;
      float l=.2126f*a[0]+.7152f*a[1]+.0722f*a[2];
      float sat=1.f+p[4]*.01f+p[10]*m*.01f;
      float shadow=unit(1.f-2*l),highlight=unit(2*l-1);
      float cx=(x+.5f)/w-.5f,cy=(y+.5f)/h-.5f;
      float f=gain*(1.f+local*m)*(1.f+shadow*p[3]*.012f+highlight*p[2]*.005f)
          *(1.f-p[8]*.016f*(cx*cx+cy*cy));
      for(int k=0;k<3;k++){
        float t=(l+(a[k]-l)*sat)*temp[k]*f;
        t=(t-.45f)*contrast+.45f;
        dst[3*j+k]=quant(t+(1-t)*p[7]*.0025f);
      }
    }
  }
}
// Compositing, including protection against the original or frozen base.
// Full alpha is an exact copy. Blend modes 0 normal, 1 screen, 2 multiply.
PC void blend16(U* dst,const U* over,const U* alpha,int n,float opacity,int mode){
  #pragma omp parallel for num_threads(6)
  for(int i=0;i<n;i++){
    if(!alpha[i]) continue;
    float f=opacity*(alpha[i]/65535.f);
    for(int k=3*i;k<3*i+3;k++){
      float a=dst[k]/65535.f,b=over[k]/65535.f;
      if(mode==1)b=1-(1-a)*(1-b);
      if(mode==2)b=a*b;
      dst[k]=quant(std::lerp(a,b,f));
    }
  }
}


// Regular .cube 3D LUT, red samples vary fastest, normalized sRGB domain.
PC void cube16(U* image,int count,const float* table,int n,float mix){
  #pragma omp parallel for num_threads(6) schedule(static)
  for(int i=0;i<count;i++){
    U* p=image+3*i;
    float f[3]; int idx=0, stride=3;
    for(int c=0;c<3;c++){
      float u=float(p[c])*(float(n-1)/65535.f);
      int j=std::min(int(u),n-2);
      f[c]=std::min(1.f,u-j);idx+=j*stride;stride*=n;
    }
    for(int c=0;c<3;c++){
      auto row=[&](int k){return std::lerp(table[k],table[k+3],f[0]);};
      auto plane=[&](int k){return std::lerp(row(k),row(k+3*n),f[1]);};
      float v=std::lerp(plane(idx+c),plane(idx+c+3*n*n),f[2]);
      p[c]=quant(std::lerp(p[c]/65535.f,v,mix));
    }
  }
}
