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

// Compositing, including protection against the original or frozen base.
// Full alpha is an exact copy. Blend modes 0 normal, 1 screen, 2 multiply.
template<bool solid>
static void blendRgb16(U* dst,const U* over,const U* alpha,int n,float opacity,int mode){
  #pragma omp parallel for num_threads(6)
  for(int i=0;i<n;i++){
    if(!alpha[i]) continue;
    float f=opacity*(alpha[i]/65535.f);
    for(int k=3*i;k<3*i+3;k++){
      float a=dst[k]/65535.f,b=over[solid?k-3*i:k]/65535.f;
      if(mode==1)b=1-(1-a)*(1-b);
      if(mode==2)b=a*b;
      dst[k]=quant(std::lerp(a,b,f));
    }
  }
}

PC void blend16(U* dst,const U* over,const U* alpha,int n,float opacity,int mode){
  blendRgb16<false>(dst,over,alpha,n,opacity,mode);
}
PC void fill16(U* dst,const U* color,const U* alpha,int n,float opacity,int mode){
  blendRgb16<true>(dst,color,alpha,n,opacity,mode);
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
