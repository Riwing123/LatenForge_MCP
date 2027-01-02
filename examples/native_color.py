"""Example for Codex: a global luminance reference and a feathered local contrast mask.
s.install(..., params={'amount':25}, panel='<Slider bind="custom.amount" />',
          native_preview={'halo':4, 'thumbnail':[160,100]})
"""
import cv2 as cv
import numpy as np


def prepare(block, roi, geometry, thumbnail):
    # All filter support is present at interior tile boundaries. At the
    # actual edges OpenCV reflects the border just like the full-image path.
    gray = cv.cvtColor(block,cv.COLOR_RGB2GRAY)
    blur = cv.GaussianBlur(gray,(9,9),1.6)
    average = float(cv.cvtColor(thumbnail,cv.COLOR_RGB2GRAY).mean())
    detail = gray[roi].astype(np.float32)-blur[roi].astype(np.float32)
    weight = np.minimum(1.,gray[roi]/max(1.,average))
    return (detail*weight.astype(np.float32))[:,:,None]


def render(image, params):
    h,w = image.shape[:2]
    thumbnail = cv.resize(image,(160,100),interpolation=cv.INTER_AREA)
    residual = prepare(image,np.s_[:,:],(0,0,w,h),thumbnail)
    delta = residual*np.float32(params['amount'])*np.float32(.01)
    return np.clip(image.astype(np.float32)+delta+.5,0.,65535.).astype(np.uint16)


native_effect = dict(params=('amount',),features=4,prepare=prepare,program=r"""
PC_FN void pc_prepare(PC_GLOBAL const pixel_t* src, PC_GLOBAL const float* aux,
                      int x,int y,int width,int height, PC_GLOBAL float* f) {
    f[0]=src[0]; f[1]=src[1]; f[2]=src[2]; f[3]=aux[0];
}
PC_FN void pc_apply(PC_GLOBAL const float* f, PC_GLOBAL const float* params,
                    PC_GLOBAL pixel_t* dst) {
    float delta=f[3]*params[0]*.01f;
    for(int c=0;c<3;++c)
        dst[c]=(pixel_t)fmin(65535.f,fmax(0.f,f[c]+delta+.5f));
}
""")
