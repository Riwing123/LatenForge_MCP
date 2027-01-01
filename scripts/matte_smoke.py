"""Test the local hair/subject alpha inference against a linked photo, in a QA folder."""
from pathlib import Path
import os,time
os.environ['PHOTOCORE_PROJECT']=str(Path(__file__).resolve().parents[1]/'.runtime/Qa-RT.pcore')
from app.media import *
from app.vision import matte,mp_data
from app.state import catalog
k=catalog()[0]['master']
for part in ['person','hair']:
    p=mp_data(k,'region',part)
    before=array(p)
    t=time.monotonic()
    out=array(matte(k,before))
    print(part,round(time.monotonic()-t,2),before.mean(),out.mean(),np.mean((out>0)&(out<65535)),flush=True)
    assert out.ndim==2 and out.min()==0 and out.max()==65535 and np.any((out>0)&(out<65535))
    (ROOT/'.runtime'/('qa-alpha-'+part+'.png')).write_bytes(encode(out,'png'))
print('PASS')
