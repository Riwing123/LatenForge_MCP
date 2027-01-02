// Source prefix: PC_GLOBAL, PC_FN, pixel_t, PC_PLANES and the trusted
// pc_prepare / pc_apply pair shared with the C++ implementation.
__kernel void prepare_tile(__global const pixel_t* src,__global const float* aux,
                           __global float* features, int x,int y,int width,int height,
                           int tw,int th,int channels) {
    int col=get_global_id(0),row=get_global_id(1),i=row*tw+col;
    pc_prepare(src+3*i,aux+channels*i,x+col,y+row,width,height,features+PC_PLANES*i);
}
__kernel void apply_tile(__global const float* features,__global const float* controls,
                         __global pixel_t* out) {
    int i=get_global_id(0);
    pc_apply(features+PC_PLANES*i,controls,out+3*i);
}
