#pragma OPENCL FP_CONTRACT OFF
__kernel void renderLocal(__global const float* src,int w,int h,int x0,int y0,int tw,
                       float exposure,float sat,__global const Handle* pts,int base,int moving,int count,
                       __global const ushort* gate,__global const float* field,int fx,int fy,int fw,int fh,
                       __global const ushort* mask,__global float* out) {
    int i=get_global_id(0),row=get_global_id(1);
    local_pixel(src,w,h,x0+i,y0+row,row*tw+i,exposure,sat,pts,base,moving,count,gate,
                field,fx,fy,fw,fh,mask,out);
}
