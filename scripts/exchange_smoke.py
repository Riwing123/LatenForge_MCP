"""Offline candidate hand-off. Use a synthetic sRGB test target, no photo or network providers."""
import io,os
from pathlib import Path
import numpy as np
from PIL import Image
from photocore import Studio,ROOT
s=Studio(7927)
assert Path(s.request('doctor')['project']).resolve()==ROOT/'.runtime/Qa.pcore'
p=ROOT/'.runtime/qa-test-pattern.png'
pattern=np.zeros((256,384,3),'uint8')
pattern[...,0]=np.arange(256)[:,None]
pattern[...,1]=80
Image.fromarray(pattern).save(p)
original=s.link(p)
k=original['meta']['id']
d=s.edit(k,original['rev'],'reset')
d=s.edit(k,d['rev'],'stroke',stroke=dict(kind='path',path='M 100 50 L 160 50 C 170 70 180 100 160 104 L 100 104 Z'))
bundle=s.prepare(k,d['rev'],padding=12)
rect=bundle['rect']
assert Image.open(bundle['source']).size==tuple(rect[2:])
with Image.open(bundle['transparent_edit_mask']) as i:assert i.getpixel((0,0))[3]==255
test=p.with_name('qa-swatches.png')
Image.new('RGB',tuple(rect[2:]),(32,210,180)).save(test)
applied=s.patch(k,d['rev'],test,rect)
def get_pixels(source):
    data=s.view(k,source=source,rect=[0,0,384,256],format='png')
    return np.asarray(Image.open(io.BytesIO(data)))
before=get_pixels('original')
after=get_pixels('current')
alpha=get_pixels('mask')
assert np.array_equal(before[alpha==0],after[alpha==0])
assert (after[70,120]==[32,210,180]).all()
print('Candidate changed',np.count_nonzero(np.any(before!=after,axis=2)),'pixels, outside mask',np.count_nonzero(np.any(before!=after,axis=2)&(alpha==0)))
try:s.patch(k,d['rev'],test,rect)
except ValueError:pass
else:raise AssertionError('late candidate overwritten new version')
print('PASS offline exchange and stale result rejection')
