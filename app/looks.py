"""Native RGB cube tables. Original recipes for exploration, no measured film stock claims."""
import numpy as np
from functools import lru_cache
from .media import put
def read_cube(raw):
    if len(raw)>20*1024*1024:raise ValueError('LUT 超过 20 MiB')
    rows=[]
    size=0
    for line in raw.decode('utf-8-sig').splitlines():
        parts=line.partition('#')[0].strip().split()
        if not parts or parts[0]=='TITLE':continue
        if parts[0]=='LUT_3D_SIZE':
            if size or len(parts)!=2:raise ValueError('无效的立方体尺寸声明')
            size=int(parts[1])
            if not 2<=size<=65:raise ValueError('仅支持 2 到 65 阶 3D LUT')
        elif parts[0] in ('DOMAIN_MIN','DOMAIN_MAX'):
            if list(map(float,parts[1:]))!=[float(parts[0]=='DOMAIN_MAX')]*3:raise ValueError('仅支持标准 0~1 输入域')
        else:
            if not size or len(parts)!=3 or len(rows)>=size**3:raise ValueError('仅支持标准 .cube 3D LUT')
            vals=[float(p) for p in parts]
            if not all(abs(v)<1e4 for v in vals):raise ValueError('LUT 数值异常')
            rows.append(vals)
    if not size or len(rows)!=size**3:raise ValueError('LUT 行数和阶数不匹配')
    return put(np.array(rows,'float32').reshape((size,size,size,3)))
@lru_cache(4)
def film(kind):
    b,g,r=np.mgrid[0:1:33j,0:1:33j,0:1:33j]
    raw=np.stack((r,g,b),axis=-1)
    y=raw@np.array([.2126,.7152,.0722])
    l=y[...,None]
    if kind=='negative':
        rgb=l+(raw-l)*.9+(.5-l)*(.10+.07*(2*l-1)**2)
        rgb+=np.array([.024,-.004,-.021])*l+np.array([-.019,.003,.033])*(1-l)
    elif kind=='chrome':
        rgb=l+(raw-l)*1.14+.60*(l-.5)*l*(1-l)
        rgb+=np.array([-.028,.006,.025])*(1-l)+np.array([.009,0,-.012])*l
    elif kind=='silver':
        l=(raw@np.array([.32,.58,.10]))[...,None]
        rgb=(.018+.973*l+.87*(l-.5)*l*(1-l))*np.ones(3)
    else:raise ValueError('未知胶片风格')
    return put(rgb.astype('float32'))
