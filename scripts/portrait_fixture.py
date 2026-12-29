"""Example coordinates for one 5304 × 7952 portrait. Adapt them before using on a different image."""
from examples.custom_portrait import portrait

def plan(s):
    def pin(label,x,y,r,ry,angle=-10):
        return dict(name=label,x=x,y=y,r=r,ry=ry,angle=angle,core=.73)
    return portrait(s,left=[(2354,3787),(2407,3840)],right=[(2693,3740),(2664,3813)],chin=(2530,3875),
        pins=[pin('眼部',2470,3565,225,84),pin('鼻尖',2499,3674,89,53),pin('嘴唇',2517,3751,124,60),
              pin('左耳饰',2317,3733,39,42),pin('右耳饰',2734,3649,42,52)],angle=-10.6)
