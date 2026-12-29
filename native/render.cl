#pragma OPENCL FP_CONTRACT OFF
inline ushort quant(float x){return (ushort)(clamp(x,0.f,1.f)*65535.f+.5f);}
inline float lerp1(float a,float b,float t){return a+(b-a)*t;}
inline float cubeval(__global const float* cube,int n,float3 rgb,int channel){
    float3 s=rgb*((n-1)*(1.f/65535.f));
    int3 i=min(convert_int3(s),(int3)(n-2));
    float3 t=min(s-convert_float3(i),(float3)(1.f));
    int p=3*(i.x+n*(i.y+n*i.z))+channel;
    float slice[2];
    for(int z=0;z<2;z++){
        int a=p+z*n*n*3,b=a+n*3;
        slice[z]=lerp1(lerp1(cube[a],cube[a+3],t.x),lerp1(cube[b],cube[b+3],t.x),t.y);
    }
    return lerp1(slice[0],slice[1],t.z);
}
__kernel void render16(__global const ushort* src,int w,int h,int x0,int y0,int tw,
                       __global const float* p,__global const Handle* pts,int base,int moving,int count,
                       __global const ushort* gate,__global const float* field,int fx,int fy,int fw,int fh,__global const ushort* mask,
                       __global const float* cube,int n,float amount,__global ushort* dst) {
    int i=get_global_id(0),row=get_global_id(1),x=i+x0,y=row+y0,j=row*tw+i;
    float3 a;
    if (!count&&!field) a=convert_float3(vload3(y*w+x,src));
    else {
        float u,v;
        source_position(x,y,j,pts,base,moving,count,gate,field,fx,fy,fw,fh,&u,&v);
        u=clamp(u,0.f,(float)(w-1));v=clamp(v,0.f,(float)(h-1));
        int ix=(int)u,iy=(int)v,s=iy*w+ix,b=s+(iy+1<h?w:0),off=ix+1<w;
        float tx=u-ix,ty=v-iy;
        for(int k=0;k<3;k++){
            a[k]=lerp1(lerp1(src[3*s+k],src[3*(s+off)+k],tx),
                       lerp1(src[3*b+k],src[3*(b+off)+k],tx),ty);
        }
    }
    a*=1.f/65535.f;
    float m=mask?mask[j]*(1.f/65535.f):0.f;
    float l=.2126f*a.x+.7152f*a.y+.0722f*a.z;
    float sat=1.f+p[4]*.01f+p[10]*m*.01f;
    float shadow=clamp(1.f-2*l,0.f,1.f),high=clamp(2*l-1,0.f,1.f);
    float cx=(x+.5f)/w-.5f,cy=(y+.5f)/h-.5f;
    float f=p[11]*(1.f+p[12]*m)*(1.f+shadow*p[3]*.012f+high*p[2]*.005f)
                    *(1.f-p[8]*.016f*(cx*cx+cy*cy));
    float3 temp=(float3)(1.f+p[5]*.003f,1.f-p[6]*.002f,1.f-p[5]*.003f);
    float3 rgb;
    for(int k=0;k<3;k++){
        float t=(l+(a[k]-l)*sat)*temp[k]*f;
        t=(t-.45f)*(1.f+p[1]*.009f)+.45f;
        rgb[k]=quant(t+(1.f-t)*p[7]*.0025f);
    }
    for(int k=0;k<3;k++)
        dst[j*3+k]=n?quant(lerp1(rgb[k]/65535.f,cubeval(cube,n,rgb,k),amount)):(ushort)rgb[k];
}
__kernel void blend16(__global ushort* dst,__global const ushort* over,__global const ushort* alpha,
                      float opacity,int mode) {
    int j=get_global_id(0);
    if(!alpha[j])return;
    float f=opacity*(alpha[j]/65535.f);
    for(int k=3*j;k<3*j+3;k++){
        float a=dst[k]/65535.f,b=over[k]/65535.f;
        if(mode==1)b=a*b;
        if(mode==2)b=1.f-(1.f-a)*(1.f-b);
        dst[k]=quant(lerp1(a,b,f));
    }
}
