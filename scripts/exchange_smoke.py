"""Offline candidate hand-off. Use a synthetic sRGB test target, no photo or network providers."""
import io,json,tempfile
from pathlib import Path
import numpy as np
from PIL import Image
from photocore import Studio,ROOT
s=Studio(7927)
assert Path(s.request('doctor')['project']).resolve()==ROOT/'.runtime/Qa-RT.pcore'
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
with tempfile.TemporaryDirectory(dir=ROOT/'.runtime') as folder:
    path=Path(folder)/'curves.path'
    path.write_text('M 20 20 C 61 10 80 10 100 20 L 90 50 L 10 50 Z',encoding='utf8')
    first=s.edit(k,applied['rev'],'strokes',file=path)
    batch=path.with_suffix('.json')
    batch.write_text(json.dumps([dict(kind='brush',points=[[23,77]],radius=10),
                                 dict(kind='brush',points=[[23,77]],radius=4,mode='subtract')]),encoding='utf8')
    second=s.edit(k,first['rev'],'strokes',file=batch)
    assert second['rev']==first['rev']+1 and s.get(k,compact=True)['mask']['strokeCount']==4
    assert s.pixels(k,[23,77,1,1],source='mask')[0,0]==0
    updated=s.edit(k,second['rev'],'stroke',index=3,stroke={'opacity':.5})
    assert 32000<s.pixels(k,[23,77,1,1],source='mask')[0,0]<33000
    try:s.edit(k,updated['rev'],'strokes',strokes=[{'points':[[12,17]]},{'kind':'path','path':'M invalid'}])
    except ValueError:pass
    else:raise AssertionError('Invalid batch accepted')
    assert s.get(k)['rev']==updated['rev']
    restored=s.edit(k,updated['rev'],'undo')
    assert restored['head']==second['head']
    assert s.edit(k,restored['rev'],'undo')['head']==first['head']
print('PASS local path, JSON batch, partial update, rollback and undo')
