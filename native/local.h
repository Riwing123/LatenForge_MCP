// Shared by OpenCL and C++. Only geometric sampling and masked adjustments.
// The source is already developed. Values outside [0,1] remain intact.
inline void local_pixel(PC_GLOBAL const float* src, int w, int h, int x, int y, int j,
                        float exposure, float sat, PC_GLOBAL const Handle* pts,
                        int base, int moving, int count, PC_GLOBAL const unsigned short* gate,
                        PC_GLOBAL const float* field, int fx,int fy,int fw,int fh,
                        PC_GLOBAL const unsigned short* mask, PC_GLOBAL float* dst) {
    float u=x,v=y;
    if (count || field) {
        source_position(x,y,j,pts,base,moving,count,gate,field,fx,fy,fw,fh,&u,&v);
        u=u<0?0:(u>w-1?w-1:u);
        v=v<0?0:(v>h-1?h-1:v);
    }
    int ix=(int)u, iy=(int)v, index=3*(iy*w+ix);
    int dx=ix+1<w?3:0, dy=iy+1<h?3*w:0;
    float tx=u-ix,ty=v-iy, a[3];
    for (int c=0;c<3;c++) {
        PC_GLOBAL const float* p=src+index+c;
        float top=p[0]+(p[dx]-p[0])*tx;
        float bottom=p[dy]+(p[dy+dx]-p[dy])*tx;
        a[c]=top+(bottom-top)*ty;
    }
    if(mask && mask[j]){
        float f=mask[j]*(1.f/65535.f);
        float luma=.2627f*a[0]+.6780f*a[1]+.0593f*a[2];
        for(int c=0;c<3;c++)a[c]=(a[c]+(a[c]-luma)*sat*f)*(1.f+exposure*f);
    }
    for(int c=0;c<3;c++)dst[3*j+c]=a[c];
}
