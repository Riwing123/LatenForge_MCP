"""Fit a local numerical atlas from an explicitly supplied static reference.
No application code, account, native library or original resource is loaded.
The fitted data stays under ignored .runtime/. Use only for local comparisons.
"""
import argparse
import json
from pathlib import Path
import os
import uuid

import cv2 as cv
import numpy as np

from .sources import ROOT

TARGET=ROOT/'.runtime'/'portrait-v4'


def read(directory):
    with np.load(directory/'warp_model_info.npz',allow_pickle=False) as meta:
        x,y=meta['axis_r'],meta['axis_g']
        anchors=meta['positions']
    if (x.shape!=(140,) or y.shape!=(146,) or anchors.shape!=(194,2)
        or not np.isfinite(anchors).all() or not np.all(np.diff(x)>0) or not np.all(np.diff(y)>0)):
        raise ValueError('Invalid reference axes')
    catalog=json.loads((directory/'warp_control.json').read_text('utf8'))
    with np.load(directory/'warp_fields_decoded.npz',allow_pickle=False) as file:
        names=[k.split('__',1)[1] for k in file.files if k.startswith('positions__')]
    if set(names)-set(catalog['application_keys']):raise ValueError('Unknown event')
    if len(set(names))!=99 or len(catalog['events'])!=105:raise ValueError('Unexpected reference version')
    table={}
    count=0
    with np.load(directory/'warp_fields_decoded.npz',allow_pickle=False) as source:
        for name in names:
            ids=source['positions__'+name].ravel().astype('int64')
            arr=source['offsets__'+name].reshape(-1,2).astype('float32')
            if (len(ids)!=len(arr) or len(ids)<1 or not np.all(np.diff(ids)>0) or ids.min()<0
                or ids.max()>=140*146 or not np.isfinite(arr).all() or np.max(abs(arr))>64):
                raise ValueError(name)
            rows,cols=divmod(ids,140)
            if np.any((rows<1)|(cols<1)|(rows>=145)|(cols>=139)):raise ValueError('Padding touched')
            field=np.zeros((144,138,2),'float32')
            field[rows-1,cols-1]=arr
            table[name]=field
            count+=len(ids)
    if count!=171314:raise ValueError('Unexpected total')
    return x[1:-1],y[1:-1],anchors,table,catalog['events']


def fit(directory):
    x,y,a,table,events=read(directory)
    from app.portrait_atlas import ROUTES
    referenced={e.lstrip('-') for e in ROUTES.values()}
    seen=set()
    # Fit on a normalized, evenly spaced lattice with padded outer lobes.
    # One horizontal face width is the unit for both axes and both vector components.
    origin=np.array([640.,516.],dtype='float32')
    width=float(a[32,0]-a[0,0])
    model={'anchors':(a[:111]-origin)/width}
    scale=72
    grid=np.arange(-88,105,dtype='float32')/scale
    mx,my=np.meshgrid(np.interp(grid*width+origin[0],x,np.arange(len(x)),left=-3,right=len(x)+3),
                      np.interp(grid*width+origin[1],y,np.arange(len(y)),left=-3,right=len(y)+3))
    mx=mx.astype('float32')
    my=my.astype('float32')
    for event in sorted(referenced):
        item=events[event]
        for direction,fields in ([('pos',[item['positive']]),('neg',[item['negative']])]
                                  if item['bidirectional'] else [('pos',item['applications'])]):
            combined=np.zeros(mx.shape+(2,),'float32')
            for name in fields:
                seen.add(name)
                # Independent regularisation per direction. Keep a small-radius
                # organ kernel to preserve eyelid peaks and a broader contour kernel.
                field=table[name]
                sigma=.48 if 'boundary' in name else .34
                xform=cv.GaussianBlur(field,(5,5),sigma)
                sampled=cv.remap(xform,mx,my,cv.INTER_CUBIC)
                sampled*=float(item['scale'])/width
                combined+=sampled
            if not np.isfinite(combined).all() or not combined.any():raise ValueError(event)
            model[event+'_'+direction]=combined.astype('float16')
    if seen!=set(table):raise ValueError(sorted(set(table)-seen))
    # Low-resolution colour transfer fit, RGB-indexed, used only inside skin.
    lut=np.load(directory/'whiten_lut64.npy',allow_pickle=False)
    if lut.shape!=(64,64,64,3) or lut.dtype!=np.uint8:raise ValueError('LUT')
    model['colour']=(lut.reshape(32,2,32,2,32,2,3).mean((1,3,5))/255.).astype('float32')
    TARGET.mkdir(exist_ok=True,parents=True)
    tmp=TARGET/(uuid.uuid4().hex+'.npz')
    np.savez_compressed(tmp,**model)
    os.replace(tmp,TARGET/'atlas.npz')
    print('Fitted',len(seen),'fields,',len(referenced),'routes,',len(model)-2,'directional templates')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('directory',type=Path)
    fit(parser.parse_args().directory)
