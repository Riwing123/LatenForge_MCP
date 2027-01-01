"""Offline comparison with Camera Raw reference TIFFs on a common pixel grid.

Use --prepare SOURCE FOLDER to create copies with one controlled XMP parameter
change per copy. Run the generated run.jsx in Photoshop yourself. --compare
FOLDER opens the TIFFs and metadata and renders Latent Forge in a temporary
project. No Adobe applications are launched or preferences modified here.
"""
import argparse
import gc
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import quoteattr

import cv2 as cv
import numpy as np
import tifffile

from scripts.bench_color import ROOT, QUANTILES, encoded_luma, measure

BASELINE=dict(Version='18.1',ProcessVersion='15.4',CameraProfile='Adobe Standard',WhiteBalance='As Shot',
              Exposure2012='0.00',Contrast2012='0',Highlights2012='0',Shadows2012='0',Whites2012='0',
              Blacks2012='0',Texture='0',Clarity2012='0',Dehaze='0',Vibrance='0',Saturation='0',
              ToneCurveName2012='Linear',Sharpness='0',LuminanceSmoothing='0',ColorNoiseReduction='0',
              LensProfileEnable='0',AutoLateralCA='0',HasCrop='False',HasSettings='True',AlreadyApplied='False')
CASES={'base':{},'ev1':{'Exposure2012':'+1.00'},'ev2':{'Exposure2012':'+2.00'},
       'evm1':{'Exposure2012':'-1.00'},'highlights':{'Highlights2012':'-100'},
       'shadows':{'Shadows2012':'+100'},'both':{'Highlights2012':'-100','Shadows2012':'+100'}}
NS='http://ns.adobe.com/camera-raw-settings/1.0/'


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def prepare(source,folder):
    if source.suffix.lower()!='.arw' or not source.is_file():
        raise ValueError('The reference script currently expects an ARW.')
    folder.mkdir(exist_ok=False)
    checksum=digest(source)
    for key,patch in CASES.items():
        copy=folder/(key+'.ARW')
        shutil.copyfile(source,copy)
        if digest(copy)!=checksum:raise ValueError('Source changed during the copy')
        fields=' '.join('crs:'+k+'='+quoteattr(v) for k,v in (BASELINE|patch).items())
        xmp=f"""<x:xmpmeta xmlns:x="adobe:ns:meta/">
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about="" xmlns:crs="{NS}" {fields} />
</rdf:RDF></x:xmpmeta>"""
        copy.with_suffix('.xmp').write_text(xmp,encoding='utf8')
    script=(ROOT/'scripts/camera_raw_check.jsx').read_text(encoding='utf8')
    with (folder/'run.jsx').open('x',encoding='utf8') as f:
        f.write(script.replace('/*CASES*/[]',json.dumps(list(CASES))))
    print(folder/'run.jsx')


def check_metadata(file,key):
    if file.stat().st_size>8*1024**2:raise ValueError('Unexpected metadata size')
    tree=ET.parse(file)
    tags={k.split('}')[-1]:v for node in tree.iter() for k,v in node.attrib.items() if k.startswith('{'+NS+'}')}
    tags.update({n.tag.split('}')[-1]:n.text for n in tree.iter() if n.tag.startswith('{'+NS+'}') and n.text})
    expected=BASELINE|CASES[key]
    for k,v in expected.items():
        if k in ('Version','HasCrop','HasSettings','AlreadyApplied'):continue
        if k not in tags:raise ValueError(f'{key} did not report {k}')
        if tags[k]!=v:
            try:
                if abs(float(tags[k])-float(v))<1e-6:continue
            except ValueError:pass
            raise ValueError(f'{key} did not apply {k}')
    return {k:tags.get(k) for k in (*BASELINE,'Temperature','Tint')}


def align(master,reference,margin=40):
    """Accept only a consistent integer translation across textured regions."""
    def detail(a):
        y=encoded_luma(a)
        return y-cv.GaussianBlur(y,(9,9),2.)
    h,w=reference.shape[:2]
    if min(h,w)<800:raise ValueError('Use a full-size reference')
    points=[]
    for y in np.linspace(180,h-480,6).astype(int):
        for x in np.linspace(180,w-480,8).astype(int):
            pattern=detail(reference[y:y+272,x:x+272])
            if np.std(pattern)<.35:continue
            sample=detail(master[y-margin:y+272+margin,x-margin:x+272+margin])
            score=cv.matchTemplate(sample,pattern,cv.TM_CCOEFF_NORMED)
            _,peak,_,(u,v)=cv.minMaxLoc(score)
            if peak>.55:points.append((u-margin,v-margin,peak))
    if len(points)<12:raise ValueError('Not enough matched patches')
    a=np.array(points)
    offsets,counts=np.unique(a[:,:2].astype(int),return_counts=True,axis=0)
    dx,dy=map(int,offsets[counts.argmax()])
    if counts.max()<.95*len(points) or min(dx,dy)<0 or h+dy>len(master) or w+dx>master.shape[1]:
        raise ValueError('Different geometry. Check the lens correction and crop before comparing pixels.')
    return dict(x=dx,y=dy,width=w,height=h,matched=len(points),consensus=int(counts.max()),
                medianScore=round(float(np.median(a[:,2])),5))


def reference(folder,key):
    from app import icc
    file=folder/(key+'.tif')
    with tifffile.TiffFile(file) as f:
        page=f.pages[0]
        if page.dtype!=np.uint16 or page.samplesperpixel!=3 or not page.is_memmappable:
            raise ValueError('Expected uncompressed 16-bit RGB')
        profile=page.tags[34675].value
        if 'srgb' not in icc.description(profile).lower():
            raise ValueError('Set the Camera Raw output to sRGB')
        return tifffile.memmap(file,mode='r'),profile


def recovery_delta(base, result, reference_base, reference_result):
    """Same aligned samples in all four buffers. Compare movement, not matching
    absolute brightness or the appearance of the default camera profiles.
    """
    if not (base.shape==result.shape==reference_base.shape==reference_result.shape):
        raise ValueError('Response samples do not share the same geometry')
    # Subtract in signed code values first to avoid rounding identical RGB
    # shifts differently at different brightness levels.
    residual = result.astype(np.int32)-base-reference_result+reference_base
    err = np.abs(encoded_luma(residual))
    return dict(n=err.size,mae=round(float(err.mean(dtype=np.float64)),5),
                p95=round(float(np.percentile(err,95)),5))


def run(folder,recovery=False):
    from app import actions,media,state,icc,pixels
    source=folder/'base.ARW'
    sha=digest(source)
    keys=('base','both') if recovery else CASES
    if any(digest(folder/(k+'.ARW'))!=sha for k in keys):
        raise ValueError('Reference inputs differ')
    meta=media.import_master(source)
    d=state.get(state.add(meta))
    baseline=actions.clean_preview(d,{'develop':{'profile':'neutral','lensMode':'none'}})
    master=pixels.render(baseline,0)
    ref,profile=reference(folder,'base')
    geometry=align(master,ref)
    x,y,w,h=(geometry[k] for k in ('x','y','width','height'))
    baseline_grid=master[y:y+h:8,x:x+w:8].copy()
    ref_grid=ref[::8,::8].copy()
    results=dict(geometry=geometry,grid=QUANTILES,measurements={})
    grid=np.s_[::max(1,(h+119)//120),::max(1,(w+159)//160)]
    for key in keys:
        tags=check_metadata(folder/(key+'-read.xmp'),key)
        ref,source_profile=reference(folder,key)
        if ref.shape!=(h,w,3) or profile!=source_profile:
            raise ValueError('Inconsistent output settings')
        settings=dict(exposure=float(tags['Exposure2012']),highlights=-int(float(tags['Highlights2012'])),
                      shadows=int(float(tags['Shadows2012'])))
        trial=baseline if key=='base' else actions.clean_preview(baseline,{'develop':settings})
        image=pixels.render(trial,0)[y:y+h,x:x+w]
        delta=icc.delta_e(icc.lab(ref[grid],profile),icc.lab(image[grid],'srgb'))
        results['measurements'][key]=dict(controls=settings,acr=measure(ref),rt=measure(image),
            metadata=tags,deltaE00=np.percentile(delta,[50,95]).round(4).tolist(),
            movement=recovery_delta(baseline_grid,image[::8,::8],ref_grid,ref[::8,::8]))
    return results


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--prepare',type=Path,nargs=2,metavar=('SOURCE','FOLDER'))
    mode.add_argument('--compare',type=Path)
    p.add_argument('--out',type=Path)
    p.add_argument('--recovery',action='store_true',help='Only compare base and combined highlight/shadow recovery')
    args=p.parse_args()
    if args.prepare:
        if args.recovery:CASES={k:CASES[k] for k in ('base','both')}
        if args.out:p.error('--out requires --compare')
        prepare(*args.prepare)
    else:
        with tempfile.TemporaryDirectory(dir=ROOT/'.runtime') as tmp:
            os.environ.update(PHOTOCORE_PROJECT=str(Path(tmp)/'Color.pcore'),PHOTOCORE_DEVICE='cpu')
            result=json.dumps(run(args.compare,args.recovery),indent=2)
            print(result)
            if args.out:
                with args.out.open('x',encoding='utf8') as f:f.write(result+'\n')
            gc.collect()
