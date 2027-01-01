// Linear-light LF compositing after RawTherapee.
#include <cstdint>
#include <algorithm>
#include <cmath>
#ifdef _OPENMP
#include <omp.h>
#endif
#ifdef _WIN32
#define PC extern "C" __declspec(dllexport)
#else
#define PC extern "C" __attribute__((visibility("default")))
#endif
#include "motion.h"
#include "local.h"
using U = uint16_t;
static int workers(int pixels) {
#ifdef _OPENMP
    // Avoid waking a full team for a small tile or an interactive patch.
    return std::max(1,std::min({12,omp_get_max_threads(),(pixels+65535)/65536}));
#else
    return 1;
#endif
}
PC void renderLocal(const float* src,int w,int h,int x0,int y0,int tw,int th,
                    float exposure,float sat,const Handle* pts,int base,int moving,int count,
                    const U* gate,const float* field,int fx,int fy,int fw,int fh,const U* mask,float* out) {
    #pragma omp parallel for num_threads(workers(tw*th)) schedule(dynamic,8)
    for(int row=0;row<th;row++)
        for(int i=0;i<tw;i++)
            local_pixel(src,w,h,x0+i,y0+row,row*tw+i,exposure,sat,pts,base,moving,count,
                        gate,field,fx,fy,fw,fh,mask,out);
}

// Scene/print composites have no 16-bit intermediate. Keep values above
// reference white and signed channels, and leave the exterior bit-exact.
template<bool solid>
static void blendLinear(float* dst, const float* over, const U* mask, int n, float opacity, int mode) {
    #pragma omp parallel for num_threads(workers(n)) schedule(static)
    for (int i=0; i<n; i++) {
        if (!mask[i]) continue;
        const float f=opacity*(mask[i]/65535.f);
        for (int k=3*i; k<3*i+3; k++) {
            float a=dst[k], b=over[solid?k-3*i:k];
            if (mode==1) b=1.f-(1.f-a)*(1.f-b);
            if (mode==2) b=a*b;
            dst[k]=std::lerp(a,b,f);
        }
    }
}
PC void blendFloat(float* dst, const float* over, const U* mask, int n, float opacity, int mode) {
    blendLinear<false>(dst,over,mask,n,opacity,mode);
}
PC void fillFloat(float* dst, const float* color, const U* mask, int n, float opacity, int mode) {
    blendLinear<true>(dst,color,mask,n,opacity,mode);
}
