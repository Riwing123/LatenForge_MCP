// Coverage is 8-bit antialiased ink. Working masks and all intermediate
// feather passes are 16-bit. Coordinates refer to the entire scaled canvas.
#include <algorithm>
#include <cmath>
#include <cstdint>
#ifdef _WIN32
#define PC extern "C" __declspec(dllexport)
#else
#define PC extern "C" __attribute__((visibility("default")))
#endif
using U = uint16_t;
using Byte = uint8_t;

struct Axis {
    int first, second;
    float weight;
};
static inline Axis coordinate(int dst, int n, double scale) {
    double p = std::clamp((dst+.5)*scale-.5, 0., double(n-1));
    int i = int(p);
    return {i, std::min(n-1,i+1), float(p-i)};
}

// Only sample the part of a lower-resolution segmentation map that is needed.
// The coordinates, including rounding, are independent of tile boundaries.
PC void mask_sample16(const U* src, int sw, int sh, int w, int h, int x0, int y0,
                      int tw, int th, U* dst) {
    const double sx=double(sw)/w, sy=double(sh)/h;
    constexpr int chunk=256;
    #pragma omp parallel for num_threads(6) if (tw*th>=131072)
    for(int x=0;x<tw;x+=chunk) {
        Axis cols[chunk];
        int len=std::min(chunk,tw-x);
        for(int i=0;i<len;i++)cols[i]=coordinate(x0+x+i,sw,sx);
        for(int y=0;y<th;y++) {
            Axis row=coordinate(y0+y,sh,sy);
            const U* a=src+size_t(row.first)*sw;
            const U* b=src+size_t(row.second)*sw;
            U* out=dst+size_t(y)*tw+x;
            for(int i=0;i<len;i++) {
                auto [l,r,t]=cols[i];
                float top=a[l]*(1-t)+a[r]*t, bottom=b[l]*(1-t)+b[r]*t;
                out[i]=U(std::nearbyint(top*(1-row.weight)+bottom*row.weight));
            }
        }
    }
}

// Fuse opacity, 8→16 conversion, and source-over / subtraction in place.
// Preserve the order of float32 rounding in OpenCV's scaled multiply.
PC void mask_stamp16(U* dst,int stride,const Byte* ink,int pitch,int w,int h,
                     const Byte* strength,int subtract) {
    #pragma omp parallel for num_threads(6) if (w*h>=131072)
    for(int y=0;y<h;y++) {
        U* row=dst+size_t(y)*stride;
        const Byte* coverage=ink+size_t(y)*pitch;
        for(int x=0;x<w;x++) {
            int a=257*strength[coverage[x]];
            if(!a)continue;
            float remaining=(row[x]*(1.f/65535.f))*(65535-a);
            row[x]=U(int(std::nearbyint(remaining))+(subtract?0:a));
        }
    }
}

PC void mask_invert16(U* data,int n) {
    #pragma omp parallel for num_threads(6) if (n>=131072)
    for(int i=0;i<n;i++)data[i]=U(65535-data[i]);
}

static inline int reflect(int i,int length) {
    if(unsigned(i)<unsigned(length))return i;
    if(length==1)return 0;
    int period=2*(length-1);
    i=std::abs(i)%period;
    return i<length?i:period-i;
}

// Rolling column sums per stripe. No full-frame integral image. The largest
// box (401 x 401) needs a 64-bit total, but a column always fits in uint32.
template<typename Total>
static void box(const U* src,U* dst,int w,int h,int r) {
    constexpr int stripe=256;
    const int n=(2*r+1)*(2*r+1);
    const float factor=1.f/n;
    #pragma omp parallel for num_threads(6) if (w*h>=65536)
    for(int x=0;x<w;x+=stripe) {
        uint32_t sums[stripe+400]={};
        int cols[stripe+400];
        int bound=std::min(stripe,w-x)+2*r;
        for(int i=0;i<bound;i++)cols[i]=reflect(x+i-r,w);
        for(int y=-r;y<=r;y++) {
            const U* row=src+size_t(reflect(y,h))*w;
            for(int i=0;i<bound;i++)sums[i]+=row[cols[i]];
        }
        for(int y=0;y<h;y++) {
            if(y) {
                const U* add=src+size_t(reflect(y+r,h))*w;
                const U* sub=src+size_t(reflect(y-r-1,h))*w;
                for(int i=0;i<bound;i++)sums[i]+=add[cols[i]]-sub[cols[i]];
            }
            Total sum=0;
            for(int i=0;i<2*r;i++)sum+=sums[i];
            U* out=dst+size_t(y)*w+x;
            for(int i=0;i<bound-2*r;i++) {
                sum+=sums[i+2*r];
                if constexpr(sizeof(Total)==4)out[i]=U(std::nearbyint(float(sum)*factor));
                else out[i]=U((sum+n/2)/n);
                sum-=sums[i];
            }
        }
    }
}

// Three box passes. The caller owns both distinct buffers, result in scratch.
PC void mask_feather16(U* input,U* scratch,int w,int h,int radius) {
    if(radius<1||radius>200||w<=0||h<=0)return;
    auto pass=radius<=90?box<uint32_t>:box<uint64_t>;
    pass(input,scratch,w,h,radius);
    pass(scratch,input,w,h,radius);
    pass(input,scratch,w,h,radius);
}
