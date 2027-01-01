"""Native analysis compared with independent NumPy and OpenCV references."""
from concurrent.futures import ThreadPoolExecutor
import os

import numpy as np
import pytest


@pytest.fixture(scope='module', autouse=True)
def isolated_project(tmp_path_factory):
    with pytest.MonkeyPatch.context() as mp:
        project=tmp_path_factory.mktemp('analysis')/'test.pcore'
        mp.setenv('PHOTOCORE_PROJECT',str(project))
        from app import media
        # Another suite may have imported media during collection and
        # removed its own project already. Bind our object and proxy stores.
        mp.setattr(media,'PROJECT',project)
        for folder in ('objects','cache','exports'):
            (project/folder).mkdir(parents=True,exist_ok=True)
        mp.setattr(media,'OBJECTS',project/'objects')
        mp.setattr(media,'CACHE',project/'cache')
        mp.setattr(media,'EXPORT',project/'exports')
        yield


@pytest.mark.parametrize('method',['legacy','round','dither'])
@pytest.mark.parametrize('channels',[3,4])
def test_endpoints_histogram_striped_proof_and_dither(method,channels):
    from app import diagnostics,quantize
    rng=np.random.default_rng(304)
    values=np.array([0,1,128,129,255,256,257,2048,50000,65279,65280,65406,65407,65534,65535],np.uint16)
    a,b=rng.choice(values,(2,317,291,channels))
    if channels==4:a,b=a[:,::-1],b[:,::-1]
    proof=(lambda block:block[:,:,:3]) if channels==4 else None
    counts,hist,ink=diagnostics.endpoints(a,b,method,proof)
    for c in range(channels):
        np.testing.assert_array_equal(hist[c],np.bincount((a[:,:,c]>>8).ravel(),minlength=256))
    assert ink==(int(a.sum(axis=2).max()) if proof else 0)
    if channels==3:
        preview=diagnostics.preview(a)
        assert preview['rgb']==hist.tolist()
        assert preview['mean']==a.mean(axis=(0,1)).tolist()
    expected={}
    for depth,limit in (('',65535),('8',255)):
        u,v=(x[:,:,:3] for x in (a,b))
        if depth:u,v=quantize.reduce8(u,method),quantize.reduce8(v,method)
        for label,value in (('White',limit),('Black',0)):
            match,base=u==value,v==value
            expected['any'+label+depth]=match.any(axis=2).sum()
            expected['all'+label+depth]=match.all(axis=2).sum()
            expected['new'+label+depth]=(match.any(axis=2)&~base.any(axis=2)).sum()
            if not depth:
                expected['newPure'+label]=(match.all(axis=2)&~base.all(axis=2)).sum()
    assert counts==expected


def test_gamut_report_matches_overlay():
    from app import diagnostics
    def encode(x):return np.where(x<=.0031308,x*12.92,1.055*np.power(np.maximum(x,0),1/2.4)-.055)
    a=np.random.default_rng(178).uniform(-.1,1.1,(257,327,3)).astype(np.float32)
    back=a.clip(0,1)
    for matrix,b,expected in (
            (np.eye(3,dtype=np.float32),None,((a<-.0002)|(a>1.0002)).any(axis=2)),
            (None,back,(abs(encode(a)-encode(back))>2/255).any(axis=2))):
        assert diagnostics.gamut(a,matrix,b,False)==int(expected.sum())
        np.testing.assert_array_equal(diagnostics.gamut(a,matrix,b,True),expected)


@pytest.mark.parametrize('sx,sy',[(2,2),(6,6),(1,1),(2,3)])
def test_raw_channel_statistics_padded_pitch_and_edges(sx,sy):
    from app.diagnostics import sensor
    rng=np.random.default_rng(92)
    frame=rng.integers(0,65536,(369,558),dtype=np.uint16)[:,9:548]
    white=[(1023,1024,16383,65535,23755)[i%5] for i in range(sx*sy)]
    frame[:2]=1024
    frame[2:4]=1025
    bayer=sx==sy==2
    stats,cells=sensor(frame,white,sx,sy,cells=bayer)
    h,w=frame.shape
    if bayer:sites=np.zeros((h//2,w//2),np.uint8)
    for i,level in enumerate(white):
        y,x=divmod(i,sx)
        plane=frame[y::sy,x::sx]
        hist=np.histogram(plane,bins=256,range=(0,level+1))[0]
        np.testing.assert_array_equal(stats[i,:256],hist)
        assert stats[i,256]==(plane>=level).sum()
        assert stats[i,257]==plane.size
        if bayer:sites+=plane[:h//2,:w//2]>=level
    if bayer:
        np.testing.assert_array_equal(cells,np.bincount(sites.ravel(),minlength=5))
    else:assert cells is None


def test_proxy_reuses_derived_file_without_remapping_master(monkeypatch):
    from app import media
    key=media.put(np.zeros((99,123,3),np.uint16))
    a=media.proxy(key,78)
    assert not a.flags.writeable
    def unexpected(*args):
        pytest.fail('a proxy hit reopened the source array')
    monkeypatch.setattr(media,'array',unexpected)
    b=media.proxy(key,78)
    np.testing.assert_array_equal(a,b)
    assert not b.flags.writeable
    with pytest.raises(ValueError):media.proxy('../bad',78)
