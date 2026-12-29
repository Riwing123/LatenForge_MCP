"""Example of an agent-authored design. All decisions and coefficients live
here, outside PhotoCore. Pass coordinates you observed yourself or estimated
from landmarks. No face detection is needed to publish or edit this design."""
import math
import numpy as np

def portrait(s,left,right,chin,pins,angle,scale=1.0):
    """Full-size x,y pairs. Each contour has an upper and lower anchor.
    Angle in degrees, scale relative to a face ~400 pixels across."""
    a=math.radians(angle)
    xaxis=np.array([math.cos(a),math.sin(a)])
    yaxis=np.array([-math.sin(a),math.cos(a)])
    def pull(name,pos,dx,dy,r,ry,power):
        tx,ty=scale*(dx*xaxis+dy*yaxis)
        return dict(name=name,x=pos[0],y=pos[1],dx=round(tx,3),dy=round(ty,3),
                    r=r*scale,ry=ry*scale,angle=angle,power=power)
    # A separate, non-radial chin adjustment with a curved falloff. Only this
    # small grid crosses the SDK. The renderer resamples it at native resolution.
    w,h=round(scale*272),round(scale*160)
    rect=[round(chin[0]-w/2),round(chin[1]-h/2),w,h]
    yy,xx=np.mgrid[-1:1:81j,-1:1:137j]
    v=yy+.27*xx+.26*xx**2
    strength=(1-xx**2)**2*(1-yy**2)**2*np.exp(-1.9*v*v)
    field=scale*strength[...,None]*(5.5*yaxis-1.2*xx[...,None]*xaxis)
    grid=s.field(field,rect)
    return dict(title='下颌与下巴的衔接',note='沿脸部倾角分别调整两侧轮廓。保护耳饰和五官，下巴单独用弧形位移场衔接。',pins=pins,controls=[
        dict(id='left',label='画面左侧轮廓',value=0,min=-1,max=1.5,step=.01,suggested=.88,
             note='左侧轮廓靠近耳饰，分两段向内收，耳垂留在原位。',
             pulls=[pull('左侧下颌角',left[0],6.5,-.2,79,104,2),pull('左侧过渡',left[1],4.6,.6,85,62,3)]),
        dict(id='right',label='画面右侧轮廓',value=0,min=-1,max=1.5,step=.01,suggested=.62,
             note='右侧与头发相邻，使用较窄的影响区。',
             pulls=[pull('右侧下颌角',right[0],-5.7,.6,60,108,3),pull('右侧过渡',right[1],-4,.5,69,76,2)]),
        dict(id='curve',label='下巴弧线',value=0,min=-1,max=1.5,step=.01,suggested=.7,fields=[grid],
             note='沿下巴弧线平滑延伸，网格边缘位移为零。')])
