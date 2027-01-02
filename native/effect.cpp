// Per-operation translation unit. Only the isolated worker compiles this
// with an explicitly trusted program, never a path supplied by a view request.
#include <cmath>
#include <cstdint>
#define PC_GLOBAL
#define PC_FN static inline
using std::exp;
using std::sqrt;
using std::fabs;
using std::fmin;
using std::fmax;
using pixel_t = PC_PIXEL;
#include "program.h"
#if defined(_WIN32)
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C" __attribute__((visibility("default")))
#endif

// The same program.h runs in OpenCL. Rows are independent, including a
// partial tile at the edge. Keep all intermediates at float32 precision.
API void prepare_tile(const pixel_t* src, const float* aux, float* features,
                      int x, int y, int width, int height, int tw, int th, int channels) {
    #pragma omp parallel for schedule(static) num_threads(6) if(tw*th>=32768)
    for (int row=0;row<th;++row) {
        for(int col=0;col<tw;++col) {
            const int i=row*tw+col;
            pc_prepare(src+3*i,aux+channels*i,x+col,y+row,width,height,features+PC_PLANES*i);
        }
    }
}

API void apply_tile(const float* features,const float* controls,pixel_t* out,int count) {
    #pragma omp parallel for schedule(static) num_threads(6) if(count>=32768)
    for(int i=0;i<count;++i) {
        pc_apply(features+PC_PLANES*i,controls,out+3*i);
    }
}
