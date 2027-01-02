"""Real isolated interpreters, synthetic RGB16 frames and disposable trust markers."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
from multiprocessing.shared_memory import SharedMemory
from pathlib import Path
import os
import shutil
import time

import numpy as np
import pytest


@pytest.fixture
def pool(tmp_path, monkeypatch):
    monkeypatch.setenv('PHOTOCORE_PROJECT', str(tmp_path))
    from app import custom
    for name in ('cache', 'operations', 'trusted'):
        (tmp_path / name).mkdir(exist_ok=True)
    monkeypatch.setattr(custom, 'PROJECT', tmp_path)
    monkeypatch.setattr(custom, 'CACHE', tmp_path / 'cache')
    monkeypatch.setattr(custom, 'TRUSTED', tmp_path / 'trusted')
    worker_pool = custom.WorkerPool()
    try:
        yield worker_pool
    finally:
        worker_pool.close()
        assert not list((tmp_path / 'cache').iterdir())


def install(root, source, **params):
    data = source.encode('utf8')
    digest = hashlib.sha256(data).hexdigest()
    (root / 'operations' / (digest + '.py')).write_bytes(data)
    (root / 'trusted' / digest).touch()
    return dict(hash=digest, params=params)


def test_reuse_and_private_frames(pool, tmp_path, monkeypatch):
    from app import custom
    names = []
    def allocate(**kwargs):
        block = SharedMemory(**kwargs)
        names.append(block.name)
        return block
    monkeypatch.setattr(custom, 'SharedMemory', allocate)
    monkeypatch.setattr(custom, 'PREVIEW_BYTES', 1024)
    op = install(tmp_path, """
import os, sys
from pathlib import Path
assert sys.flags.isolated and Path(__file__).is_file()
Path('loaded-once').touch(exist_ok=False)
def render(image, params):
    print('a noisy plugin', flush=True)
    os.write(1, b'log' * 10000)
    assert not list(Path('.').glob('*.npy'))
    image += params.pop('偏移')
    return image[:, ::-1]
""", 偏移=7)
    a = np.arange(105, dtype=np.uint16).reshape(5, 7, 3)[:, ::-1]
    a.setflags(write=False)
    first = pool.render(a, op, 'a')
    assert op['params'] == {'偏移': 7}
    op['params']['偏移'] = 10
    for shape in [(5,7,3), (8,8,3), (30,50,3), (4,3,3)]:
        out = pool.render(np.zeros(shape, np.uint16), op, 'a')
        assert out.shape == shape and np.all(out == 10)
    assert pool.status() == dict(workers=1, busy=0, starts=1, renders=5, timeouts=0)
    assert first.flags.c_contiguous and np.array_equal(first, a[:, ::-1] + 7)
    # One initial allocation, one growth, one transient large export.
    assert len(names) == 3
    for name in [names[0], names[2]]:
        with pytest.raises(FileNotFoundError):
            SharedMemory(name=name)
    pool.close()
    with pytest.raises(FileNotFoundError):
        SharedMemory(name=names[1])


def test_concurrent_docs_and_algorithm_switch(pool, tmp_path):
    op = install(tmp_path, """
import time
photo = None
def render(image, params):
    global photo
    if photo is None:
        photo = image[0, 0, 0]
    assert photo == image[0, 0, 0]
    time.sleep(.01)
    return image + params['delta']
""")
    def request(i):
        photo = i % 2
        img = np.full((10,9,3), photo, dtype=np.uint16)
        out = pool.render(img, dict(op, params={'delta':i}), str(photo))
        assert np.all(out == photo + i)
    with ThreadPoolExecutor(max_workers=6) as threads:
        list(threads.map(request, range(24)))
    assert pool.status()['starts'] == 2
    request(0)
    other = install(tmp_path, 'def render(image, params): return 65535-image')
    assert pool.render(np.zeros((1,1,3),np.uint16), other, '0').min() == 65535
    request(0)
    assert pool.status()['workers'] == 2 and pool.status()['starts'] == 3


def test_worker_rechecks_trust_and_content(pool, tmp_path):
    op = install(tmp_path, 'def render(image, params): return image')
    a = np.zeros((8, 9, 3), dtype=np.uint16)
    stamp = tmp_path / 'trusted' / op['hash']
    script = tmp_path / 'operations' / (op['hash'] + '.py')
    pool.render(a, op, 'a')
    stamp.unlink()
    with pytest.raises(ValueError, match='信任'):
        pool.render(a, op, 'a')
    assert not pool.status()['workers']
    stamp.touch()
    pool.render(a, op, 'a')
    script.write_text('raise AssertionError()', encoding='utf8')
    with pytest.raises(ValueError, match='版本'):
        pool.render(a, op, 'a')
    assert not pool.status()['workers']


def test_viewport_reuses_exact_pixels_but_not_stale_or_untrusted_frames(pool,tmp_path,monkeypatch):
    from app import custom
    op=install(tmp_path,"def render(image, params): return image[:, ::-1]+params['lift']",lift=9)
    frame=np.arange(180,dtype=np.uint16).reshape(5,12,3)
    reads=[]
    def source():
        reads.append(True)
        return frame
    def tile(x,master='one'):
        return pool.render(source,op,'doc',inspection=(master,np.s_[1:4,x:x+4]))
    first=tile(1)
    first[:]=0
    assert np.array_equal(tile(3),frame[:,::-1][1:4,3:7]+9)
    assert len(reads)==1
    op['params']['lift']=11
    assert np.array_equal(tile(2),frame[:,::-1][1:4,2:6]+11)
    assert len(reads)==2
    monkeypatch.setattr(custom,'INSPECTION_BYTES',frame.nbytes-1)
    tile(1,'two')
    tile(3,'two')
    assert len(reads)==4
    monkeypatch.setattr(custom,'INSPECTION_BYTES',frame.nbytes)
    tile(3)
    (tmp_path/'trusted'/op['hash']).unlink()
    with pytest.raises(ValueError,match='信任'):
        tile(3)


def test_drag_uses_independent_lane_during_inspection(pool,tmp_path):
    # A blocked full render must not hold a slider behind its pipe.
    from threading import Event
    op=install(tmp_path,'def render(image, params): return image+1')
    img=np.zeros((6,8,3),np.uint16)
    waiting,release=Event(),Event()
    def full():
        waiting.set()
        assert release.wait(15)
        return img
    with ThreadPoolExecutor(max_workers=2) as threads:
        tile=threads.submit(pool.render,full,op,'doc',inspection=('one',np.s_[:2,:3]))
        try:
            assert waiting.wait(5)
            slider=threads.submit(pool.render,img,op,'doc',interactive=True)
            assert np.all(slider.result(timeout=10)==1)
            assert pool.status()['workers']==2
        finally:
            release.set()
        assert tile.result().shape==(2,3,3)


@pytest.mark.parametrize('failure, message', [
    ('return image[:1]', 'RGB16'),
    ('return image.astype("uint8")', 'RGB16'),
    ('raise RuntimeError("算法故障")', '算法故障'),
    ('import os; os._exit(12)', '扩展进程'),
])
def test_bad_result_or_crash_is_discarded(pool, tmp_path, failure, message):
    op = install(tmp_path, f"""
def render(image, params):
    if params['fail']:
        image[:] = 42
        {failure}
    return image
""", fail=True)
    img = np.zeros((9, 5, 3), np.uint16)
    with pytest.raises(ValueError, match=message):
        pool.render(img, op, 'x')
    assert not pool.status()['workers'] and not img.any()
    op['params']['fail'] = False
    assert not pool.render(img, op, 'x').any()
    assert pool.status()['starts'] == 2


def test_timeout_recovery_and_idle_release(pool, tmp_path):
    op = install(tmp_path, """
import time
def render(image, params):
    time.sleep(params['delay'])
    return image
""", delay=0)
    img = np.full((9, 5, 3), 127, np.uint16)
    pool.render(img, op, 'x')
    pool.timeout = .2
    with pytest.raises(ValueError, match='超时'):
        pool.render(img, dict(op, params={'delay':10}), 'x')
    assert pool.status()['timeouts'] == 1 and not pool.status()['workers']
    pool.timeout, pool.idle = 10, .1
    assert np.array_equal(img, pool.render(img, op, 'x'))
    end = time.monotonic() + 5
    while pool.status()['workers'] and time.monotonic() < end:
        time.sleep(.02)
    assert not pool.status()['workers']


def test_float_worker_contract(pool,tmp_path):
    op=install(tmp_path,"""
import numpy as np
def render(image, params):
    assert image.dtype==np.float32
    return image * np.float32(params['gain'])
""",gain=.25)
    frame=np.linspace(-1.,8.,36*35*3,dtype=np.float32).reshape(36,35,3)
    with pytest.raises(ValueError):
        pool.render(frame,op,'doc')
    op['colorSpace']='linear-rec2020'
    for i in range(2):
        result=pool.render(frame,op,'doc')
        assert result.dtype==np.float32 and np.array_equal(result,frame*.25)
    assert pool.status()['starts']==1
    for body in ('image.astype("uint16")','image*float("nan")','image[:,:,0]'):
        bad=install(tmp_path,'def render(image, params): return '+body)
        bad['colorSpace']='linear-rec2020'
        with pytest.raises(ValueError):
            pool.render(frame,bad,'doc')


@pytest.mark.parametrize('device',['cpu','gpu'])
def test_native_tiles_reuse_features_and_preserve_reference(pool,tmp_path,monkeypatch,device):
    import cv2 as cv
    from app import custom
    from examples.native_color import render
    if device=='cpu' and not (shutil.which('g++') or shutil.which('clang++')):
        pytest.skip('No C++ compiler')
    monkeypatch.setenv('PHOTOCORE_DEVICE',device)
    op=install(tmp_path,(custom.ROOT/'examples/native_color.py').read_text(encoding='utf8'),amount=33)
    op['nativePreview']=dict(halo=4,thumbnail=[160,100])
    frame=np.random.default_rng(1001).integers(0,65536,(585,1089,3),dtype=np.uint16)
    def inspect(x,master):
        roi=np.s_[208:522,x:x+387]
        out=pool.render(lambda:frame,op,'photo',inspection=(master,roi),interactive=True)
        assert cv.absdiff(out,render(frame,op['params'])[roi]).max()<=1
        return pool.status()['native'][0]
    first=inspect(612,'a')
    if device=='gpu' and not first['backend'].startswith('OpenCL'):
        assert os.getenv('PHOTOCORE_REQUIRE_GPU')!='1',first
        pytest.skip('OpenCL GPU unavailable')
    if device=='cpu':assert first['backend']=='C++',first
    assert first['prepared']==4 and first['pixels']<frame.shape[0]*frame.shape[1]
    op['params']['amount']=-42
    second=inspect(671,'a')
    assert second['hits']==4 and second['prepared']==4 and second['controlsOnly']
    frame[:]=65535-frame
    third=inspect(671,'b')
    assert third['prepared']==8 and third['hits']==4 and not third['controlsOnly']
    reads=[]
    def get_window(roi):
        reads.append('region')
        return frame[roi]
    def full():
        reads.append('full')
        return frame
    for value in (8,17):
        op['params']['amount']=value
        roi=np.s_[62:189,310:580]
        out=pool.render(full,op,'photo',inspection=('c',roi),tile_source=(1089,585,get_window),interactive=True)
        assert cv.absdiff(out,render(frame,op['params'])[roi]).max()<=1
    assert reads==['full','region']
    # Ordinary renders use the script's canonical full-image function.
    assert np.array_equal(pool.render(frame,op,'photo'),render(frame,op['params']))


def test_local_native_companion_is_scoped_to_trusted_content(pool,tmp_path,monkeypatch):
    from app import custom
    import photocore
    from examples.native_color import render
    if not (shutil.which('g++') or shutil.which('clang++')):
        pytest.skip('No C++ compiler')
    monkeypatch.setenv('PHOTOCORE_DEVICE','cpu')
    source=custom.ROOT/'examples/native_color.py'
    op=install(tmp_path,source.read_text(encoding='utf8').split('native_effect =')[0],amount=47)
    monkeypatch.setattr(photocore,'ROOT',tmp_path)
    monkeypatch.setattr(custom,'TRUSTED',tmp_path/'.runtime/trusted')
    custom.TRUSTED.mkdir(parents=True)
    sdk=photocore.Studio(thread='')
    monkeypatch.setattr(sdk,'request',lambda name:{'project':str(tmp_path)})
    with pytest.raises(ValueError,match='trusted'):
        sdk.accelerate(op['hash'],source)
    (custom.TRUSTED/op['hash']).touch()
    assert not custom.native_profile(op)
    digest=sdk.accelerate(op['hash'],source,halo=4,thumbnail=[160,100])
    frame=np.random.default_rng(90).integers(0,65536,(111,145,3),dtype=np.uint16)
    out=pool.render(frame,op,'a',native=True)
    assert np.max(np.abs(out.astype(int)-render(frame,op['params'])))<=1
    assert pool.status()['native'][0]['backend']=='C++'
    assert not custom.native_profile(dict(op,hash='e'*64))
    (custom.TRUSTED/'native'/(digest+'.py')).write_text('raise SystemExit()',encoding='utf8')
    assert not custom.native_profile(op)
    assert np.array_equal(pool.render(frame,op,'a',native=True),render(frame,op['params']))
    sdk.accelerate(op['hash'],None)
    assert not custom.native_profile(op)


def test_broken_native_effect_uses_original_renderer(pool,tmp_path):
    from app import custom
    op=install(tmp_path,'def render(image,params): return 65535-image')
    op['nativePreview']={}
    img=np.full((25,31,3),666,np.uint16)
    assert np.all(pool.render(img,op,'demo',native=True)==65535-666)
    assert pool.status()['native'][0]['backend']=='Python'
    for invalid in ({'halo':-1},{'halo':True},{'thumbnail':[0,128]},{'path':'arbitrary'}):
        with pytest.raises(ValueError):custom.preview_layout(invalid)
