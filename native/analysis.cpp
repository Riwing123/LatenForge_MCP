// Whole-frame analysis. Every exported function is synchronous and borrows its
// input/output arrays for this call only. No Python, OpenCV or CMM dependency.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <memory>
#include <mutex>
#include <utility>
#include <type_traits>
#ifdef _OPENMP
#include <omp.h>
#endif
#ifdef _WIN32
#define PC extern "C" __declspec(dllexport)
#else
#define PC extern "C" __attribute__((visibility("default")))
#endif
using U=uint16_t;
using Count=uint64_t;
namespace {
bool validSize(int w,int h) {
    return w>0 && h>0 && int64_t(w)*h<=INT32_MAX/4;
}
constexpr int maxWorkers=12;
int workers(int64_t n) {
#ifdef _OPENMP
    return std::min({maxWorkers,omp_get_max_threads(),int(1+n/65536)});
#else
    return 1;
#endif
}

} // namespace

// Per-thread counters stay private throughout a stripe. The same kernel
// accumulates RGB display stats and the CMYK ink histogram without materializing
// low/high planes, quantized copies, or full-image masks.
namespace {
struct alignas(64) Totals {
    Count hist[4][256]{};
    Count sum[4]{};
    Count count[14]{};
    unsigned maxInk=0;
};

template<int channels,bool diagnostics>
void accumulate(Totals& t,const U* image,const U* rgb,const U* ref,int w,int h,int y0,
                int mode,const uint32_t* noise) {
    #pragma omp for schedule(static)
    for(int y=0;y<h;y++) {
        const uint32_t* row=noise?noise+257*((y0+y)%257):nullptr;
        for(int x=0;x<w;x++) {
            int i=y*w+x;
            auto p=image+channels*i;
            for(int c=0;c<channels;c++) {
                t.hist[c][p[c]>>8]++;
                if constexpr(!diagnostics)t.sum[c]+=p[c];
            }
            if constexpr(channels==4) {
                t.maxInk=std::max(t.maxInk,unsigned(p[0]+p[1]+p[2]+p[3]));
            }
            if constexpr(diagnostics) {
                const U* a=rgb+3*i;
                const U* b=ref+3*i;
                int lo=std::min({a[0],a[1],a[2]}),hi=std::max({a[0],a[1],a[2]});
                int l0=std::min({b[0],b[1],b[2]}),h0=std::max({b[0],b[1],b[2]});
                // Exact endpoints for legacy >> 8 and (value+offset)/257.
                int offset=row?int(row[x%257]):128;
                int black=mode==0?256:257-offset,white=mode==0?65280:65535-offset;
                auto n=t.count;
                n[0]+=hi==65535; n[1]+=lo==65535;
                n[2]+=lo==0; n[3]+=hi==0;
                n[4]+=(hi==65535)&(h0<65535); n[5]+=(lo==0)&(l0>0);
                n[6]+=(lo==65535)&(l0<65535); n[7]+=(hi==0)&(h0>0);
                n[8]+=hi>=white; n[9]+=lo<black;
                n[10]+=(hi>=white)&(h0<white); n[11]+=(lo<black)&(l0>=black);
                n[12]+=lo>=white; n[13]+=hi<black;
            }
        }
    }
}
} // namespace

// Mode -1: preview histogram + channel sums. Modes 0/1/2: legacy, round, dither.
// Caller zeroes the result once. Striped CMYK conversions append in place.
PC int measure16(const U* image,const U* rgb,const U* ref,int w,int h,int channels,
                 int y0,int mode,const uint32_t* noise,Count* histogram,Count* result) {
    if(!validSize(w,h) || !image || !result || !histogram || (channels!=3 && channels!=4) ||
       y0<0 || y0>INT32_MAX-h || mode < -1 || mode>2 || (mode==2 && !noise) ||
       (mode>=0 && (!rgb || !ref)) || (mode<0 && channels!=3))return -1;
    int n=workers(int64_t(w)*h);
    Totals totals[maxWorkers];
    #pragma omp parallel num_threads(n)
    {
#ifdef _OPENMP
        auto& t=totals[omp_get_thread_num()];
#else
        auto& t=totals[0];
#endif
        if(mode<0)accumulate<3,false>(t,image,rgb,ref,w,h,y0,mode,noise);
        else if(channels==3)accumulate<3,true>(t,image,rgb,ref,w,h,y0,mode,noise);
        else accumulate<4,true>(t,image,rgb,ref,w,h,y0,mode,noise);
    }
    for(int j=0;j<n;j++) {
        for(int c=0;c<channels;c++) {
            if(mode<0)result[c]+=totals[j].sum[c];
            for(int i=0;i<256;i++)histogram[256*c+i]+=totals[j].hist[c][i];
        }
        if(mode>=0) {
            for(int i=0;i<14;i++)result[i]+=totals[j].count[i];
            result[14]=std::max(result[14],Count(totals[j].maxInk));
        }
    }
    return 0;
}

// Sensor buffers can have optical-black margins at the end of each row.
// Walk whole CFA cells directly in the borrowed LibRaw frame. The histogram
// includes an exact right endpoint at white + 1, matching numpy.histogram.
// Incomplete border cells contribute to site totals but never to cell counts.
namespace {
constexpr int channelBins=258;
template<bool bayer>
void sensorRows(const U* src,int w,int h,int stride,int sx,int sy,
                const uint32_t* white,Count* totals) {
    if constexpr(bayer) {sx=2;sy=2;}
    #pragma omp for schedule(static)
    for(int y=0;y<h;y+=sy) {
        for(int x=0;x<w;x+=sx) {
            int saturated=0;
            for(int j=0;j<sy && y+j<h;j++) {
                const U* row=src+size_t(y+j)*stride+x;
                for(int i=0;i<sx && x+i<w;i++) {
                    int c=j*sx+i;
                    uint32_t value=row[i],limit=white[c];
                    auto stats=totals+c*channelBins;
                    if(value<=limit+1)stats[std::min(255u,value*256u/(limit+1))]++;
                    stats[256]+=value>=limit;
                    stats[257]++;
                    if constexpr(bayer)saturated+=value>=limit;
                }
            }
            if constexpr(bayer) {
                if(x+1<w && y+1<h)totals[4*channelBins+saturated]++;
            }
        }
    }
}
} // namespace

PC int measureSensor(const U* src,int w,int h,int stride,int sx,int sy,
                     const uint32_t* white,Count* result,Count* cells) noexcept {
    if(!src || !white || !result || !validSize(w,h) || stride<w || sx<1 || sy<1 ||
       sx>16 || sy>16 || (cells && (sx!=2 || sy!=2)))return -1;
    for(int c=0;c<sx*sy;c++)if(white[c]==UINT32_MAX)return -1;
    try {
        const int n=workers(int64_t(w)*h);
        const int bins=sx*sy*channelBins;
        const int pitch=(bins+5+7)&~7;
        auto data=std::make_unique<Count[]>(size_t(n)*pitch);
        #pragma omp parallel num_threads(n)
        {
            auto row=data.get();
#ifdef _OPENMP
            row+=pitch*omp_get_thread_num();
#endif
            if(cells)sensorRows<true>(src,w,h,stride,sx,sy,white,row);
            else sensorRows<false>(src,w,h,stride,sx,sy,white,row);
        }
        for(int j=0;j<n;j++) {
            const auto row=data.get()+j*pitch;
            for(int i=0;i<bins;i++)result[i]+=row[i];
            if(cells)for(int i=0;i<5;i++)cells[i]+=row[bins+i];
        }
        return 0;
    } catch(...) {return -2;}
}

// For reports only the total is needed. A preview can request an additional
// byte mask. Matrix and round-trip profile tests are deliberately distinct.
PC int countGamut(const float* src,int n,const float* matrix,const float* back,uint8_t* mask) {
    if(!src || n<=0 || n>INT32_MAX/3 || bool(matrix)==bool(back))return -1;
    int total=0;
    #pragma omp parallel for num_threads(workers(n)) reduction(+:total) schedule(static)
    for(int i=0;i<n;i++) {
        bool outside=false;
        auto p=src+3*i;
        if(matrix) {
            for(int c=0;c<3;c++) {
                auto r=matrix+3*c;
                float v=p[0]*r[0]+p[1]*r[1]+p[2]*r[2];
                outside|=v<-.0002f || v>1.0002f;
            }
        } else {
            auto encode=[](float v){return v<=.0031308f?12.92f*v:1.055f*std::pow(v,1.f/2.4f)-.055f;};
            for(int c=0;c<3;c++) {
                if(std::abs(encode(p[c])-encode(back[3*i+c]))>2.f/255.f) {
                    outside=true;
                    break;
                }
            }
        }
        if(mask)mask[i]=uint8_t(outside);
        total+=outside;
    }
    return total;
}

// Keep the exact Little CMS implementation already resolved by app/icc.py.
using Ciede2000=double(*)(const double*,const double*,double,double,double);
PC void deltaE00(Ciede2000 fn,const double* a,const double* b,int n,double* dst) {
    if(!fn || !a || !b || !dst || n<=0 || n>INT32_MAX/3)return;
    #pragma omp parallel for num_threads(workers(int64_t(n)*64)) schedule(static)
    for(int i=0;i<n;i++)dst[i]=fn(a+3*i,b+3*i,1.,1.,1.);
}
