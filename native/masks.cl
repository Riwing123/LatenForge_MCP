// Two sliding sums per pass. Each work item walks a short run, so no
// full-frame scans or cross-workgroup synchronization are required.
#pragma OPENCL FP_CONTRACT OFF
inline int reflected(int i,int length) {
    if((uint)i<(uint)length)return i;
    if(length==1)return 0;
    int period=2*(length-1);
    i=abs(i)%period;
    return i<length?i:period-i;
}
__kernel void mask_columns(__global const ushort* src,__global uint* tmp,
                           int w,int h,int r,int invert) {
    int x=get_global_id(0),y0=get_global_id(1)*32;
    uint sum=0;
    for(int i=y0-r;i<y0+r;i++)sum+=src[reflected(i,h)*w+x];
    for(int y=y0;y<min(h,y0+32);y++){
        sum+=src[reflected(y+r,h)*w+x];
        tmp[y*w+x]=invert?65535u*(2*r+1)-sum:sum;
        sum-=src[reflected(y-r,h)*w+x];
    }
}
__kernel void mask_rows(__global const uint* tmp,__global ushort* dst,
                        int w,int r,float factor) {
    int y=get_global_id(1),x0=get_global_id(0)*16;
    tmp+=y*w;
    uint sum=0;
    // This path handles radii through 90. Larger boxes use uint64 on CPU.
    for(int i=x0-r;i<x0+r;i++)sum+=tmp[reflected(i,w)];
    for(int x=x0;x<min(w,x0+16);x++){
        sum+=tmp[reflected(x+r,w)];
        dst[y*w+x]=convert_ushort_sat_rte(convert_float_rte(sum)*factor);
        sum-=tmp[reflected(x-r,w)];
    }
}
