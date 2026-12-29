// Compiled by both OpenCL C and C++20. Shape records are ten contiguous floats.
// Manual controls remain independent of a plan's pins and frozen motion mask.
#ifndef PC_GLOBAL
#define PC_GLOBAL
#endif
typedef struct {
    float x,y,dx,dy,invx,invy,c,s,power,core;
} Handle;
inline float distance2(Handle t,float x,float y) {
    float u=(x*t.c+y*t.s)*t.invx;
    float v=(y*t.c-x*t.s)*t.invy;
    return u*u+v*v;
}
inline void source_position(int x,int y,int j,PC_GLOBAL const Handle* pts,int base,int moving,int count,
                            PC_GLOBAL const unsigned short* gate,PC_GLOBAL const float* field,
                            int fx,int fy,int fw,int fh,float* u,float* v){
    float bx=0,by=0,dx=0,dy=0;
    if(field && x>=fx && y>=fy && x<fx+fw && y<fy+fh){
        int a=2*((y-fy)*fw+x-fx);
        dx=field[a];dy=field[a+1];
    }
    for(int k=0;k<moving;k++){
        Handle t=pts[k];
        float d=1.0f-distance2(t,x-(t.x+t.dx),y-(t.y+t.dy));
        if(d<=0)continue;
        float amount=d;
        for(int n=1;n<(int)t.power;n++)amount*=d;
        if(k<base){bx+=amount*t.dx;by+=amount*t.dy;}
        else {dx+=amount*t.dx;dy+=amount*t.dy;}
    }
    if(dx==0 && dy==0){*u=x-bx;*v=y-by;return;}
    float scale=gate?gate[j]*(1.0f/65535.0f):1.0f;
    for(int k=moving;k<count;k++){
        Handle p=pts[k];
        float d=distance2(p,x-p.x,y-p.y);
        if(d<=p.core){scale=0;break;}
        if(d<1.0f){
            float t=(d-p.core)/(1.0f-p.core);
            scale*=t*t*(3.0f-2.0f*t);
        }
    }
    *u=x-bx-dx*scale;
    *v=y-by-dy*scale;
}
