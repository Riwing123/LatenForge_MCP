"""Pure mask tests work with synthetic arrays, without opening any photo."""
import os
import numpy as np
import cv2 as cv
import pytest
from app import masks,compute
from app.state import Mask


def spec(**kw):return Mask(**kw).model_dump()


def test_long_ink_across_tiles_and_crop(monkeypatch):
    monkeypatch.setenv('PHOTOCORE_DEVICE','cpu')
    w,h=2133,1157
    d=dict(w=w,h=h)
    brush=[[21,49],[2110,1118],[1490,119],[12,1025]]
    poly=[[40,18],[1811,120],[50,1058]]
    m=spec(strokes=[dict(kind='polygon',points=poly),dict(kind='brush',points=brush,radius=19,mode='subtract')])
    first=np.zeros((h,w),'uint8')
    cv.fillPoly(first,[np.int32(poly)],255,lineType=cv.LINE_AA)
    ink=np.zeros_like(first)
    cv.polylines(ink,[np.int32(brush)],False,255,38,lineType=cv.LINE_AA)
    for pt in (brush[0],brush[-1]):cv.circle(ink,pt,19,255,-1,lineType=cv.LINE_AA)
    reference=cv.multiply(first.astype('uint16')*257,65535-ink.astype('uint16')*257,scale=1/65535.)
    # Compute the partial view before the complete mask to test alignment.
    tile=masks.alpha(m,d,w,h,(995,974,110,130))
    assert np.array_equal(tile,reference[974:1104,995:1105])
    assert np.array_equal(masks.alpha(m,d,w,h),reference)


@pytest.mark.parametrize('radius',[1,13,90,91,200])
def test_feather_halo_and_borders(monkeypatch,radius):
    monkeypatch.setenv('PHOTOCORE_DEVICE','cpu')
    h,w=389,2101
    src=np.random.default_rng(88).integers(0,65536,(h,w),dtype='uint16')
    monkeypatch.setattr(masks,'array',lambda _:src)
    m=spec(asset='reference',invert=True,feather=radius)
    d=dict(w=w,h=h)
    expected=65535-src
    for _ in range(3):expected=cv.blur(expected,(2*radius+1,)*2)
    crop=masks.alpha(m,d,w,h,(1015,0,1086,260))
    got=masks.alpha(m,d,w,h)
    assert np.array_equal(crop,got[:260,1015:])
    assert cv.absdiff(got,expected).max()<=2


@pytest.mark.parametrize('shape',[(1,1),(1,21),(15,1),(100,89)])
def test_large_radius_small_dimensions(shape,monkeypatch):
    monkeypatch.setenv('PHOTOCORE_DEVICE','cpu')
    a=np.random.default_rng(42).integers(0,65536,shape,dtype='uint16')
    b=a.copy()
    for _ in range(3):b=cv.blur(b,(401,401))
    assert np.array_equal(masks._finish(a,200,False)[0],b)


def test_resized_mask_reuses_immutable_tiles(monkeypatch):
    src=np.random.default_rng(20).integers(0,65536,(601,980),dtype='uint16')
    reads=[]
    def read(key):
        reads.append(key)
        return src
    monkeypatch.setattr(masks,'array',read)
    d=dict(w=980,h=601)
    m=spec(asset='cached-preview',invert=True)
    expected=65535-cv.resize(src,(485,297),interpolation=cv.INTER_AREA)
    first=masks.alpha(m,d,485,297)
    assert np.array_equal(first,expected)
    first.fill(0)
    assert np.array_equal(masks.alpha(m,d,485,297),expected)
    assert reads==['cached-preview']


def test_sampling_absolute_coordinates(monkeypatch):
    src=np.random.default_rng(18).integers(0,65536,(211,501),dtype='uint16')
    monkeypatch.setattr(masks,'array',lambda _:src)
    w,h=3109,1271
    got=masks.alpha(spec(asset='sample'),dict(w=w,h=h),w,h,(987,930,1583,341))
    expected=cv.resize(src,(w,h),interpolation=cv.INTER_LINEAR)[930:,987:2570]
    assert got.shape==expected.shape and cv.absdiff(got,expected).max()<=1


def test_incremental_edit_and_mutation_safety(monkeypatch):
    w,h=3300,330
    d=dict(w=w,h=h)
    src=np.full((h,w),2020,'uint16')
    monkeypatch.setattr(masks,'array',lambda _:src)
    m=spec(asset='dirty',feather=4,strokes=[dict(kind='brush',points=[[150,128]],radius=15)])
    a=masks.alpha(m,d,w,h)
    a[:]=0
    before=masks.status()
    # Crossing the tile boundary with the feather halo dirties the neighbour.
    m['strokes'][0]['points']=[[1003,128]]
    b=masks.alpha(m,d,w,h)
    after=masks.status()
    assert after['hits']-before['hits']==2
    assert after['misses']-before['misses']==2
    assert b[128,150]==2020 and b[128,1003]>2020 and b[128,1024]>2020
    assert np.all(src==2020)
    assert masks.status()['cachedMiB']<=96


def test_gpu_matches_native_and_failure_produces_same_result(monkeypatch):
    a=np.random.default_rng(91).integers(0,65536,(1157,1041),dtype='uint16')
    monkeypatch.setenv('PHOTOCORE_DEVICE','cpu')
    expected=masks._finish(a.copy(),19,True)[0]
    monkeypatch.setenv('PHOTOCORE_DEVICE','gpu')
    out,gpu=masks._finish(a.copy(),19,True)
    assert np.array_equal(out,expected)
    if os.getenv('PHOTOCORE_REQUIRE_GPU')=='1':assert gpu,compute.status()
    class Broken:
        def feather(self,*args):raise RuntimeError('test mask failure')
    monkeypatch.setattr(compute,'_backend',Broken())
    monkeypatch.setattr(compute,'_status',dict(compute._status,fallback='',maskFallback=''))
    out,gpu=masks._finish(a.copy(),19,True)
    assert not gpu and np.array_equal(out,expected)
    assert compute.status()['maskFallback']=='test mask failure' and not compute.status()['fallback']


def test_invalid_region_and_wrong_asset(monkeypatch):
    with pytest.raises(ValueError):masks.alpha(spec(),dict(w=40,h=40),40,40,(22,22,30,30))
    monkeypatch.setattr(masks,'array',lambda _:np.zeros((4,4,3),'uint16'))
    with pytest.raises(ValueError):masks.alpha(spec(asset='bad'),dict(w=40,h=40),40,40)


def test_working_set_larger_than_cache(monkeypatch):
    from collections import OrderedDict
    monkeypatch.setattr(masks,'_tiles',OrderedDict())
    monkeypatch.setattr(masks,'_bytes',0)
    monkeypatch.setattr(masks,'LIMIT',2*1024*32*2)
    src=np.full((32,3072),8721,'uint16')
    monkeypatch.setattr(masks,'array',lambda _:src)
    m=spec(asset='wide',feather=1)
    d=dict(w=3072,h=32)
    a=masks.alpha(m,d,3072,32)
    before=masks.status()
    assert np.array_equal(a,masks.alpha(m,d,3072,32))
    after=masks.status()
    assert after['hits']-before['hits']==2
    assert after['misses']-before['misses']==1
    assert masks._bytes<=masks.LIMIT
