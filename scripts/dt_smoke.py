"""Check non-noop darktable history, XMP re-import and sensor inspection on linked RAW, off the main project."""
import os,json,uuid
from pathlib import Path
root=Path(__file__).resolve().parents[1]
os.environ['PHOTOCORE_PROJECT']=str(root/'.runtime/dtQA.pcore')
from app.media import *
meta=json.loads((ROOT/'.runtime/meta0.json').read_text())
src=Path(meta['path'])
assert filehash(src)==meta['hash']
frame,recipe=dark_master(src,[dict(operation='exposure',params=dict(exposure=-1.25))])
orig=np.load(root/'data/Studio.pcore/objects'/(meta['master']+'.npy'),mmap_mode='r')
print(frame.shape,frame.dtype,frame.mean(),orig.mean(),sidecar(recipe).stat().st_size,flush=True)
assert frame.mean() < orig.mean()*.94
restore,recipe2=dark_master(src,[],sidecar(recipe))
print('XMP reload abs diff',cv.absdiff(frame,restore).mean(),flush=True)
assert cv.absdiff(frame,restore).mean()<1
assert len(read_raw(src,'histogram')['channels'])==4
assert len(read_raw(src,'sample',(50,50,2,2))['values'])==2
assert filehash(src)==meta['hash']
print('PASS')
