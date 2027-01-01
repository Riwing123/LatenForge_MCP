"""Independent ICC references and optional Photoshop exchange check.

Run with the project Python. No Adobe files are redistributed. --prepare creates
a NEW scratch folder of synthetic samples and a script that can be run by
Photoshop. --verify only reads those samples and their round-tripped copies.
"""
import argparse
from io import BytesIO
import json
import os
from pathlib import Path
import tempfile

import numpy as np
from PIL import ImageCms
import tifffile

from app import icc

ROOT=Path(__file__).resolve().parents[1]
REFERENCES={'display-p3':'image-P3.icc','adobe-rgb':'AdobeRGB1998.icc','prophoto-rgb':'ProPhoto.icm'}


def chart(side=17):
    a=np.linspace(0,65535,side).round().astype(np.uint16)
    return np.stack(np.meshgrid(a,a,a,indexing='ij'),axis=-1).reshape(side,-1,3)


def statistics(values):
    p=np.percentile(values,[50,95,100])
    return dict(samples=values.size,p50=float(p[0]),p95=float(p[1]),maximum=float(p[2]))


def reference(folder):
    data=chart()
    output={}
    for space,name in REFERENCES.items():
        path=folder/name
        if path.is_file():
            ref=path.read_bytes()
            if icc.model(ref)!='RGB':
                raise ValueError('Expected an RGB reference')
            output[space]=dict(profile=icc.description(ref),
                deltaE00=statistics(icc.delta_e(icc.lab(data,space),icc.lab(data,ref))))
    if not output:raise ValueError('No matching reference profiles')
    return output


def prepare(folder,printer=None):
    from app import exporting,media,state
    folder=folder.resolve()
    folder.mkdir(exist_ok=False)
    a=chart(33).reshape(33,-1,3)
    rng=np.random.default_rng(709)
    data=np.concatenate((a,np.repeat(np.linspace(0,65535,a.shape[1],dtype=np.uint16)[None,:,None],3,axis=2),
                         rng.integers(0,65536,(146,a.shape[1],3),dtype=np.uint16)))
    meta=dict(id='abc123',name='calibration.tif',raw=False,
              master=media.put(data),w=data.shape[1],h=data.shape[0])
    state.add(meta)
    doc=state.get(meta['id'])
    cases={k:('tif',k,16) for k in icc.SPACES}
    cases.update(float=('tif','linear-rec2020',32),psd=('psd','display-p3',16),
                 png=('png','prophoto-rgb',16),jpg=('jpg','adobe-rgb',8))
    if printer:
        row=icc.register(printer.read_bytes())
        if row.get('model')!='CMYK':raise ValueError('Expected a CMYK print profile')
        cases['cmyk']=('tif',row['id'],16)
    files=[]
    for name,(fmt,space,bits) in cases.items():
        o=dict(space=space,depth=bits,name=name,includeOriginal=fmt=='psd')
        item=exporting.save_image(doc,fmt,o)
        file=Path(item['path'])
        with (folder/file.name).open('xb') as target:
            target.write(file.read_bytes())
        files.append(dict(name=file.name,space=space,depth=bits,model=item['colorModel'],
                          width=item['width'],height=item['height'],description=icc.description(icc.profile(space))))
    with (folder/'cases.json').open('x',encoding='utf8') as out:
        json.dump(files,out,ensure_ascii=False,indent=2)
    script=(ROOT/'scripts/photoshop_check.jsx').read_text(encoding='utf8')
    with (folder/'run.jsx').open('x',encoding='utf8') as out:
        out.write(script.replace('/*CASES*/[]',json.dumps([i['name'] for i in files])))
    return dict(files=len(files),script=str(folder/'run.jsx'))


def tag(data):
    return ImageCms.getProfileName(ImageCms.ImageCmsProfile(BytesIO(data))).strip()


def verify(folder):
    cases=json.loads((folder/'cases.json').read_text(encoding='utf8'))
    report={}
    for row in cases:
        name=row['name']
        if Path(name).name!=name:raise ValueError('Unexpected file name')
        with tifffile.TiffFile(folder/('back-'+name+'.tif')) as f:
            page=f.pages[0]
            after=page.asarray()
            if page.planarconfig==2:
                after=after.transpose(1,2,0)
            assert after.shape[:2]==(row['height'],row['width'])
            assert page.bitspersample==row['depth']
            profile=page.tags[34675].value
            assert icc.model(profile)==row['model']
        item=dict(name=tag(profile),depth=row['depth'],model=icc.model(profile))
        if name.endswith('.tif'):
            with tifffile.TiffFile(folder/name) as before:
                source=before.pages[0].asarray()
                original=before.pages[0].tags[34675].value
            item['profilePreserved']=original==profile
            item['codeError']=statistics(np.abs(source.astype(np.float64)-after))
            if row['depth']==16:
                item['deltaE00']=statistics(icc.delta_e(icc.lab(source[::3,::2],original),
                                                        icc.lab(after[::3,::2],profile)))
            path=folder/('srgb-'+name+'.tif')
            if path.is_file():
                with tifffile.TiffFile(path) as srgb:
                    converted=srgb.pages[0].asarray()
                    profile=srgb.pages[0].tags[34675].value
                local=icc.convert(source,original,'srgb',intent='relative',bpc=True)
                item['psRgbDifference']=statistics(icc.delta_e(icc.lab(local[::3,::2],'srgb'),
                                                                icc.lab(converted[::3,::2],profile)))
        report[name]=item
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--reference',type=Path,help='User-owned reference ICC directory')
    p.add_argument('--prepare',type=Path,help='New directory for Photoshop test files')
    p.add_argument('--printer',type=Path,help='Optional user-owned print ICC')
    p.add_argument('--verify',type=Path,help='Read existing Photoshop results')
    p.add_argument('--out',type=Path)
    args=p.parse_args()
    if not (args.reference or args.prepare or args.verify):
        p.error('Select --reference, --prepare or --verify')
    result={'lcms':icc.version()}
    if args.reference:
        result['reference']=reference(args.reference)
    if args.prepare:
        with tempfile.TemporaryDirectory(dir=ROOT/'.runtime') as tmp:
            os.environ['PHOTOCORE_PROJECT']=str(Path(tmp)/'ICC.pcore')
            result['fixtures']=prepare(args.prepare,args.printer)
    if args.verify:
        result['exchange']=verify(args.verify)
    data=json.dumps(result,ensure_ascii=False,indent=2)
    print(data)
    if args.out:
        with args.out.open('x',encoding='utf8') as out:out.write(data+'\n')
