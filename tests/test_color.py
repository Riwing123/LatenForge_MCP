"""Colour management contracts. No live studio, camera files or Adobe install needed."""
from io import BytesIO
import os
from pathlib import Path
from uuid import uuid4

import numpy as np
from PIL import Image,ImageCms
import pytest
import tifffile


@pytest.fixture(scope="module", autouse=True)
def isolated_project(tmp_path_factory):
    # Other engine modules can already have loaded their isolated test project.
    project = tmp_path_factory.mktemp('color')/'Test.pcore'
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv('PHOTOCORE_PROJECT', str(project))
        from app import media
        assert media.PROJECT != media.ROOT/'data/Studio-RT.pcore'
        yield


def document(pixels, **meta):
    from app import media, state
    h,w = pixels.shape[:2]
    key = uuid4().hex
    state.add(dict(id=key, master=media.put(pixels), raw=False, w=w, h=h,
                   name='chart.tif') | meta)
    return state.get(key)


def change(d, op='edit', **values):
    from app.actions import apply
    return apply(d['meta']['id'], dict(op=op,base=d['rev'],**values),'user')


@pytest.fixture
def chart():
    # Exclude the boundary in round trips measuring matrix/transfer precision.
    return np.random.default_rng(1026).integers(5200,59500,(47,99,3),dtype=np.uint16)


@pytest.mark.parametrize('space',['srgb','display-p3','adobe-rgb','prophoto-rgb','linear-rec2020'])
def test_precision_and_icc_round_trip(space,chart,tmp_path):
    from app import icc, media, color, state
    profile=icc.profile(space)
    assert icc.register(profile)['id']==space
    assert ImageCms.ImageCmsProfile(BytesIO(profile)).profile.is_matrix_shaper
    encoded=icc.convert(chart,'srgb',space)
    recovered=icc.convert(encoded,space,'srgb')
    assert np.abs(chart.astype(int)-recovered).max()<20
    path=tmp_path/(space+'.tif')
    tifffile.imwrite(path,encoded,photometric='rgb',metadata=None,iccprofile=profile)
    meta=media.import_master(path)
    state.add(meta)
    d=state.get(meta['id'])
    assert d['color']['engine']=='RawTherapee' and meta['info']['bits']==16
    assert color.describe(d)['tagged']
    assert np.abs(color.output(d,0,space).astype(int)-encoded).max()<=3
    assert len(np.unique(media.array(meta['master'])[:,:,0]))>256
    assert np.array_equal(media.array(meta['master']),recovered)


def test_parallel_icc_is_bit_exact_across_callers(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from app import icc

    # Odd row counts, negative strides and unclamped float pixels exercise the
    # same native transform on multiple requests without aliasing stripes.
    rng=np.random.default_rng(5831)
    samples=rng.uniform(-.25,1.6,(561,501,3)).astype(np.float32)[::-1,::-1]
    def run(offset):
        encoded=icc.convert(samples[offset:],'linear-rec2020','display-p3',np.uint16,'relative',True)
        decoded=icc.convert(encoded[:,::-1],'display-p3','prophoto-rgb',np.float32)
        return encoded,decoded
    monkeypatch.setattr(icc,'_WORKERS',1)
    reference=run(0)
    monkeypatch.setattr(icc,'_WORKERS',4)
    with ThreadPoolExecutor(3) as clients:
        for i,results in enumerate(clients.map(run,range(3))):
            for actual,expected in zip(results,reference):
                np.testing.assert_array_equal(actual,expected[i:])


def test_profile_assignment_uses_original_samples_and_is_reversible(chart,tmp_path):
    from app import media,icc,state,pixels
    p=tmp_path/'untagged.tif'
    tifffile.imwrite(p,chart,photometric='rgb',metadata=None)
    m=media.import_master(p)
    state.add(m)
    d=state.get(m['id'])
    assert not d['color']['tagged']
    assigned=change(d,'assign_profile',space='display-p3')
    assert assigned['color']['inputModel']=='RGB'
    assert assigned['color']['assigned']=='display-p3' and assigned['color']['wide']
    assert np.array_equal(pixels.render(assigned,0,source='base'),icc.convert(chart,'display-p3','srgb'))
    assert np.array_equal(pixels.render(assigned,0,source='original'),chart)
    second=change(assigned,'assign_profile',space='adobe-rgb')
    assert np.array_equal(pixels.render(second,0,source='base'),icc.convert(chart,'adobe-rgb','srgb'))
    back=change(second,'undo')
    assert back['state']['master']==assigned['state']['master']
    restored=change(back,'assign_profile',space='original')
    assert np.array_equal(pixels.render(restored,0),chart)
    assert media.filehash(p)==m['hash']
    tifffile.imwrite(p,chart[::-1],photometric='rgb')
    with pytest.raises(ValueError,match='原片已变化'):
        change(restored,'assign_profile',space='adobe-rgb')
    assert state.get(m['id'])['head']==restored['head']


def test_lab_delta_and_quantized_overlay(chart):
    from app import icc,color
    # Sharma, Wu, Dalal (2005) CIEDE2000 test pair 1.
    assert float(icc.delta_e([50,2.6772,-79.7751],[50,0,-82.7485]))==pytest.approx(2.0425,abs=.00005)
    neutral=np.array([[[0]*3,[65535]*3,[32768]*3]],np.uint16)
    lab=icc.lab(neutral,'srgb')
    np.testing.assert_allclose(lab[0,:,0],[0,100,53.39],atol=.01)
    np.testing.assert_allclose(lab[0,:,1:],0,atol=.01)
    chart[0,:2]=[[128]*3,[65407]*3]
    d=document(chart)
    assert np.array_equal(color.overlay(d,0,'clipping'),chart)
    assert np.array_equal(color.overlay(d,0,'clipping8')[0,:2],[[0,0,65535],[65535,0,0]])
    report=color.analyze(d)
    assert report['counts']['anyWhite8']==report['counts']['allBlack8']==1
    assert report['deltaE00']['maximum']<.02
    assert 1<=report['deltaE00']['samples']<=4096
    for space in ['adobe-rgb','display-p3','prophoto-rgb','linear-rec2020']:
        mapped=icc.convert(chart,'srgb',space)
        delta=icc.delta_e(icc.lab(chart,'srgb'),icc.lab(mapped,space))
        assert np.percentile(delta,95)<.01 and np.max(delta)<.05


def test_real_wide_primary_and_orientation(tmp_path):
    from app import media, icc, color
    src=np.array([[[0,65535,0],[65535,0,0],[9000,25600,49152]],
                  [[0,0,65535],[65535]*3,[0]*3]],np.uint16)
    path=tmp_path/'p3.tiff'
    tifffile.imwrite(path,src,photometric='rgb',metadata=None,iccprofile=icc.builtin('display-p3'),
                     extratags=[(274,'H',1,6,False)])
    info={}
    display=media.decode(path,capture=info)
    d=document(display,info=info)
    orig=np.rot90(src,-1)
    assert np.abs(color.output(d,0,'display-p3').astype(int)-orig).max()<6
    assert color.analyze(d,'srgb')['counts']['outOfGamut']>=3
    assert color.analyze(d,'display-p3')['counts']['outOfGamut']==0
    assert np.max(abs(icc.convert(display,'srgb','display-p3').astype(int)-orig))>5000
    out=color.overlay(d,0,'gamut','srgb')
    assert np.array_equal(out[0,1],[65535,9500,48500])
    assert np.array_equal(media.array(d['meta']['master']),display)


def test_alpha_unmanaged_and_corrupt_tags(chart,tmp_path):
    from app import media,icc
    from app.exporting import _png, Options
    alpha=np.arange(chart.shape[0]*chart.shape[1],dtype=np.uint16).reshape(chart.shape[:2])
    path=tmp_path/'alpha.png'
    path.write_bytes(_png(np.dstack([chart,alpha]),Options(space='prophoto-rgb')))
    rgb=media.decode(path,True)
    assert np.array_equal(rgb[:,:,3],alpha)
    assert np.array_equal(rgb[:,:,:3],icc.convert(chart,'prophoto-rgb','srgb'))
    with pytest.raises(ValueError):
        media.decode(path)
    for data in [b'bad',icc.SRGB[:129],icc.SRGB.replace(b'RGB ',b'CMYK'),bytes(icc.MAX_ICC+1)]:
        with pytest.raises(ValueError):
            icc.register(data)
    for space in ['../profiles/default','icc-../some','icc-'+'0'*64]:
        with pytest.raises(ValueError):
            icc.profile(space)
    # A valid third-party profile reuses a built-in description. Its identity
    # and the interpretation of its primaries must not depend on that label.
    p=icc.builtin('display-p3').replace('Display P3'.encode('utf-16be'),'sRGB      '.encode('utf-16be'))
    custom=icc.register(p)
    assert custom['id'].startswith('icc-') and icc.profile(custom['id'])==p
    assert icc.register(p)==custom
    assert any(row['id']==custom['id'] for row in icc.catalog()['profiles'])
    assert not np.array_equal(icc.convert(chart,custom['id'],'srgb'),chart)


@pytest.mark.parametrize('fmt',['jpg','webp','tif','png','psd'])
def test_wide_export_conversion_and_proof(fmt,chart):
    from app import exporting,icc,color,media
    d=document(chart)
    opts={'space':'adobe-rgb','intent':'relative'}
    if fmt=='psd':
        d=change(d,patch={'mask':{'invert':True}})
        d=change(d,'fill',color='#c48040')
        opts['includeOriginal']=True
    record=exporting.save_image(d,fmt,opts)
    path=Path(record['path'])
    target=color.output(d,0,opts['space'],opts['intent'])
    profile=icc.builtin(opts['space'])
    if fmt=='tif':
        with tifffile.TiffFile(path) as f:
            assert f.pages[0].tags[34675].value==profile
            assert np.array_equal(f.asarray(),target)
    elif fmt=='psd':
        raw=path.read_bytes()
        assert profile in raw and b'8BIMLr16' in raw
        size=chart.shape[0]*chart.shape[1]
        assert np.array_equal(np.frombuffer(raw[-6*size:],'>u2').reshape(3,-1).T.reshape(chart.shape),target)
        assert np.full(size,target[0,0,0],dtype='>u2').tobytes() in raw[:-6*size]
    else:
        with Image.open(path) as im:
            assert im.info['icc_profile']==profile
        if fmt=='png':
            assert np.array_equal(media._read_samples(path,False)[0],target)
    data,_,size=exporting.proof(d,fmt,opts)
    with Image.open(BytesIO(data)) as proof:
        assert proof.info['icc_profile']==profile and size>0
    assert record['embedded'] and record['space']=='adobe-rgb'


def test_embedded_gray_tiff_preserves_16_bits(tmp_path):
    from app import media,icc
    import ctypes as ct
    lib=icc._lib()
    ctor=lib.cmsCreateGrayProfile
    ctor.argtypes=[ct.c_void_p,ct.c_void_p]
    ctor.restype=ct.c_void_p
    gamma=(ct.c_double*1)(2.2)
    white=(ct.c_double*3)(.3457,.3585,1.)
    curve=lib.cmsBuildParametricToneCurve(None,1,gamma)
    assert curve
    try:
        handle=ctor(white,curve)
        assert handle
    finally:
        lib.cmsFreeToneCurve(curve)
    try:
        size=ct.c_uint32()
        assert lib.cmsSaveProfileToMem(handle,None,ct.byref(size))
        data=ct.create_string_buffer(size.value)
        assert lib.cmsSaveProfileToMem(handle,data,ct.byref(size))
        profile=data.raw[:size.value]
    finally:
        lib.cmsCloseProfile(handle)
    assert icc.model(profile)=='GRAY'
    with pytest.raises(ValueError):icc.register(profile)
    gradient=np.arange(65536,dtype=np.uint16).reshape(256,256)
    path=tmp_path/'gray.tif'
    for family in ('minisblack','miniswhite'):
        tifffile.imwrite(path,gradient if family=='minisblack' else 65535-gradient,photometric=family,iccprofile=profile)
        info={}
        image=media.decode(path,capture=info)
        assert info['inputModel']=='GRAY'
        with pytest.raises(ValueError,match='RGB'):
            media.decode(path,assign='srgb')
        assert image.shape==(256,256,3) and image.dtype==np.uint16
        assert np.unique(image[:,:,1]).size>60000 and np.ptp(image,axis=2).max()<=4
        assert (np.diff(image[:,:,1].astype(int).ravel())>=0).all()


def test_print_intrinsic_channels_and_ink_coverage(chart,tmp_path):
    from app import media,icc,color,exporting
    location=Path(os.environ.get('WINDIR','C:/Windows'))/'System32/spool/drivers/color/RSWOP.icm'
    if not location.exists():
        pytest.skip('No local CMYK profile')
    data=location.read_bytes()
    item=icc.register(data)
    assert item['model']=='CMYK'
    space=item['id']
    chart[:4]=0
    chart[4:8]=65535
    doc=document(chart)
    out=color.output(doc,0,space)
    assert out.shape==(*chart.shape[:2],4) and out[:4,:,3].max()>0
    report=color.analyze(doc,space,True)
    assert report['model']=='CMYK' and report['gamutMethod']=='roundtrip'
    sample=color.sample(doc,0,0,0,space,paper=True)
    assert sample['rgb16'] is None and sample['cmyk']==(out[0,0].astype(float)*100/65535).round(2).tolist()
    assert report['inkMax']==round(int(out.sum(axis=2).max())*100/65535,2)
    assert [sum(h) for h in report['histogram']]==[chart.size//3]*4
    assert report['counts']['newWhite']==0
    expected=icc.convert(out,space,'srgb',np.uint16,'relative',True)
    assert np.array_equal(expected,color.proof(doc,0,space))
    paper=color.proof(doc,0,space,paper=True)
    assert np.array_equal(paper,icc.convert(out,space,'srgb',np.uint16,'absolute',False))
    assert not np.array_equal(paper,expected)
    with pytest.raises(ValueError):
        color.proof(doc,0,'display-p3',paper=True)
    assert np.array_equal(out,color.output(doc,0,space))
    for kind in ('clipping','clipping8','gamut'):
        assert color.overlay(doc,0,kind,space).shape==chart.shape
    for fmt in ('psd','jpg','png','webp','cutout'):
        with pytest.raises(ValueError,match='CMYK'):
            exporting.options(doc,fmt,{'space':space})
    for depth in (8,16):
        options=dict(space=space,depth=depth,width=43,height=23,zip=True)
        info=exporting.save_image(doc,'tif',options)
        assert info['embedded'] and info['colorModel']=='CMYK'
        path=Path(info['path'])
        with tifffile.TiffFile(path) as tf:
            t=tf.pages[0]
            assert t.photometric==5 and t.samplesperpixel==4 and not t.extrasamples
            assert t.tags[34675].value==data
            ink=exporting._resize(out,(43,23),'auto')
            if depth==8:
                ink=((ink.astype(np.uint32)+128)//257).astype(np.uint8)
            np.testing.assert_array_equal(t.asarray(),ink)
        imported={}
        rgb=media.decode(path,True,capture=imported)
        assert imported['inputModel']=='CMYK'
        assert np.array_equal(rgb,icc.convert(ink,space,'srgb'))
        body,mime,estimate=exporting.proof(doc,'tif',options)
        with Image.open(BytesIO(body)) as im:
            assert im.mode=='RGB' and im.info['icc_profile']==icc.SRGB
            assert mime=='image/png' and estimate==info['bytes']
    # Composite first in linear RGB. An untouched pixel retains the same
    # separation. A solid edit must not blend CMYK ink percentages.
    selected=change(doc,'stroke',stroke={'points':[[69,21]],'radius':7})
    filled=change(selected,'fill',color='#af019a',opacity=.57)
    ink=color.output(filled,0,space)
    np.testing.assert_array_equal(ink[:,:40],out[:,:40])
    assert not np.array_equal(ink[21,69],out[21,69])
    floats=color.output(filled,0,'linear-rec2020',depth=32)
    np.testing.assert_array_equal(ink,icc.convert(floats,'linear-rec2020',space,np.uint16,'perceptual',True))
    np.testing.assert_array_equal(color.output(filled,0,space,rect=(50,17,23,13)),ink[17:30,50:73])
    file=tmp_path/'inks.jpg'
    ink8=(out>>8).astype(np.uint8)
    cmyk=Image.frombytes('CMYK',ink8.shape[1::-1],ink8.tobytes())
    cmyk.save(file)
    with pytest.raises(ValueError,match='CMYK'):media.decode(file)
    cmyk.save(file,icc_profile=data)
    with Image.open(file) as im:
        assert np.array_equal(media.decode(file),icc.convert(np.asarray(im),space,'srgb'))
    with pytest.raises(ValueError):
        media.decode(file,assign='srgb')
    tifffile.imwrite(tmp_path/'untagged.tif',out,photometric='separated',metadata=None)
    with pytest.raises(ValueError,match='CMYK'):
        media.decode(tmp_path/'untagged.tif')


def test_histogram_and_clipping_are_non_destructive(chart):
    from app import color,pixels
    chart[0,:2]=[0,0,0],[65535,65535,65535]
    d=document(chart)
    stats=color.analyze(d,full=True)
    assert stats['counts']['newWhite']==stats['counts']['newBlack']==0
    assert stats['counts']['allWhite']==stats['counts']['allBlack']==1
    assert np.all(np.sum(stats['histogram'],axis=1)==stats['pixels'])
    assert np.array_equal(color.overlay(d,0,'clipping')[0,:2],[[0,0,65535],[65535,0,0]])
    assert np.array_equal(pixels.render(d,0),chart)


def test_dithered_export_equals_proof_and_overlays(chart):
    from app import color,exporting,quantize
    full=np.arange(65536,dtype=np.uint16).reshape(256,256)
    rounded=quantize.reduce8(full,'round')
    assert np.array_equal(rounded,np.rint(full.astype(float)/257).astype(np.uint8))
    assert np.array_equal(quantize.reduce8(full,'legacy'),full>>8)
    # Balanced phases and common threshold across channels keep gray neutral.
    gray=np.full((257,257,3),33440,np.uint16)
    coded=quantize.reduce8(gray,'dither')
    assert np.ptp(coded,axis=2).max()==0 and np.unique(coded).size==2
    assert float(coded.mean())==pytest.approx(33440/257)
    assert np.array_equal(coded[50:,123:],quantize.reduce8(gray[50:,123:],'dither',123,50))
    for method in ('legacy','dither','round'):
        known=np.arange(256,dtype=np.uint16)[None,:]*257
        assert np.array_equal(known,quantize.reduce8(known,method).astype(np.uint16)*257)
    a=np.stack((full,full,full),axis=2)
    doc=document(a)
    for enabled in (False,True):
        method='dither' if enabled else 'round'
        expected=quantize.reduce8(a,method)
        opts=dict(depth=8,dither=enabled)
        for fmt in ('png','psd','tif'):
            info=exporting.save_image(doc,fmt,opts)
            assert info['quantization']==method
            with Image.open(info['path']) as result:
                np.testing.assert_array_equal(np.asarray(result),expected)
            data,mime,_=exporting.proof(doc,fmt,opts)
            assert mime=='image/png'
            with Image.open(BytesIO(data)) as view:
                np.testing.assert_array_equal(np.asarray(view),expected)
        overlay=color.overlay(doc,0,'clipping8',dither=enabled)
        partial=color.overlay(doc,0,'clipping8',rect=(61,1,79,255),dither=enabled)
        assert np.array_equal(overlay[1:,61:140],partial)
        counts=color.analyze(doc,full=True,dither=enabled)['counts']
        for level,channel,label in [(0,2,'Black'),(255,0,'White')]:
            marked=expected[:,:,0]==level
            assert counts['all'+label+'8']==int(marked.sum())
            assert np.array_equal((overlay[:,:,channel]==65535)&(overlay[:,:,1]==0),marked)
    with pytest.raises(ValueError,match='抖动'):exporting.options(doc,'tif',dict(dither=True,depth=16))


def test_color_sampler_reads_pixels(chart):
    from app import pixels,color
    d=document(chart)
    result=color.sample(d,0,0)
    assert result['pixels']==9 and result['rect']==[0,0,3,3]
    assert result['rgb16']==np.rint(chart[:3,:3].mean(axis=(0,1))).tolist()
    d=document(np.broadcast_to(np.array([30111,29405,24897],np.uint16),(7,13,3)).copy())
    report=color.sample(d,4,3,radius=0,space='prophoto-rgb')
    assert report['pixels']==1 and report['model']=='RGB'
    assert report['rgb16']==color.output(d,0,'prophoto-rgb')[3,4].tolist()
    assert report['balance'] is None
    for point in [(-1,0),(13,1),(2,7),(0,0,11),(0,0,-1),(False,0)]:
        with pytest.raises(ValueError):
            color.sample(d,*point)


def test_raw_highlight_cells_ignore_incomplete_edges():
    from app.media import _bayer_clipping
    frame=np.zeros((5,7),np.uint16)
    channels=[]
    for i,color in enumerate('RGGB'):
        y,x=divmod(i,2)
        channels.append(dict(x=x,y=y,channel=color,white=110+i))
        frame[y:4:2,x:6:2]=np.where(np.arange(6).reshape(2,3)>i,110+i,109+i)
    frame[-1]=frame[:,-1]=65535
    result=_bayer_clipping(frame,channels)
    assert result==dict(total=6,partial=3,full=2,bySaturatedSites=[1,1,1,1,2],omittedSites=11)
    assert _bayer_clipping(frame[:1],channels) is None
    assert _bayer_clipping(frame,channels[:-1]) is None
    assert _bayer_clipping(frame,channels[:3]+[{**channels[3],'channel':'G'}]) is None
    # Cross a processing block boundary.
    assert _bayer_clipping(np.tile(frame[:4,:6],(135,1)),channels)['full']==270


def test_float_stage_and_legacy_fallback(chart,monkeypatch):
    from app import pixels,media,color,actions
    monkeypatch.setenv('PHOTOCORE_DEVICE','cpu')
    d=document(chart,raw=True)
    s=d['state']
    raw=np.linspace(-.02,3,chart.size,dtype='float32').reshape(chart.shape)
    d['meta']['info']={'wide':media.put(raw)}
    s['mask']['invert']=True
    s['tone']['localEV']=-.6
    reference=pixels.render(d,0,linear=True)
    screen=pixels.render(d,0)
    received=[]
    def passthrough(image,op,document):
        received.append(image.copy())
        return image.copy()
    monkeypatch.setattr(pixels,'execute_custom',passthrough)
    for stage in ('after','before'):
        s['custom']={'hash':'a'*64,'params':{},'colorSpace':'linear-rec2020','toneStage':stage}
        assert color.describe(d)['compatibility']==[]
        assert np.allclose(pixels.render(d,0,linear=True),reference,atol=1e-6)
        assert received[-1].dtype==np.float32
        assert np.array_equal(received[-1],raw if stage=='after' else reference)
        assert np.array_equal(pixels.render(d,0),screen)
        assert np.array_equal(pixels.render(d,rect=(2,1,19,23),linear=True),reference[1:24,2:21])
        with pytest.raises(ValueError):
            actions.clean_preview(d,{'process':1})
    s['custom'].pop('colorSpace')
    assert color.describe(d)['compatibility']==['custom']
    assert color.output(d,0,'linear-rec2020',depth=32).dtype==np.float32
    assert received[-1].dtype==np.uint16


@pytest.mark.parametrize('space',['srgb','display-p3','linear-rec2020'])
def test_local_adjustments_keep_unselected_pixels_exact(space,tmp_path,monkeypatch):
    from app import media,state,color,pixels,icc
    # Include reds, greens and blues on the gamut boundary, and signed float
    # values well above white. A zero mask must be a true identity.
    original=np.random.default_rng(78).integers(0,65536,(254,405,3),np.uint16)
    original[:3]=np.eye(3,dtype=np.uint16)[:,None,:]*65535
    if space=='linear-rec2020':
        original=original.astype(np.float32)/36553.-.12
    src=tmp_path/(space+'.tif')
    tifffile.imwrite(src,original,photometric='rgb',iccprofile=icc.profile(space))
    d=state.get(state.add(media.import_master(src)))
    d=change(d,'stroke',stroke={'points':[[45,45]],'radius':18})
    d=change(d,patch={'mask':{'feather':5}})
    outside=pixels.render(d,0,source='mask')==0
    assert outside.any() and not outside.all()
    for device in ('cpu','gpu'):
        monkeypatch.setenv('PHOTOCORE_DEVICE',device)
        for tone in ({},{'exposure':.45,'highlights':10}):
            base=change(d,patch={'tone':{'localEV':0,'localSat':0},**({'develop':tone} if tone else {})})
            d=change(base,patch={'tone':{'localEV':1.2,'localSat':70}})
            for dst,depth in [('srgb',16),('display-p3',16),('linear-rec2020',32)]:
                before,after=[color.output(v,0,dst,depth=depth) for v in (base,d)]
                np.testing.assert_array_equal(after[outside],before[outside],err_msg=str((device,tone,dst)))
                assert not np.array_equal(after[~outside],before[~outside])
                tile=color.output(d,0,dst,depth=depth,rect=(31,29,60,48))
                np.testing.assert_array_equal(tile,after[29:77,31:91])


def test_solid_colour_blend_matches_an_entire_plane(chart):
    from app import pixels
    rng=np.random.default_rng(231)
    mask=rng.integers(0,65536,chart.shape[:2],np.uint16)
    mask[:3]=0
    mask[4:7]=65535
    for base in (chart,chart.astype(np.float32)/23000.-.38):
        solid=base[10:11,12:13].copy()
        plane=np.broadcast_to(solid,base.shape).copy()
        for mode in ('normal','screen','multiply'):
            expanded,compact=base.copy(),base.copy()
            pixels.blend(expanded,plane,mask,.82,mode)
            pixels.blend(compact,solid,mask,.82,mode)
            np.testing.assert_array_equal(expanded,compact)
            np.testing.assert_array_equal(compact[:3],base[:3])


def test_managed_layers_preserve_gamut_masks_and_history(chart,tmp_path):
    from app import media,state,icc,color,exporting,pixels
    chart[:,:32]=[2500,64120,8600]  # outside the sRGB triangle
    src=tmp_path/'p3.tif'
    tifffile.imwrite(src,chart,photometric='rgb',iccprofile=icc.builtin('display-p3'))
    d=state.get(state.add(media.import_master(src)))
    space='display-p3'
    original=color.output(d,0,space)
    display=icc.convert(pixels.render(d,0),'srgb',space)
    assert np.max(np.abs(display[:,:32].astype(int)-original[:,:32]))>1000
    d=change(d,'stroke',stroke={'kind':'brush','points':[[58,20]],'radius':12})
    filled=change(d,'fill',color='#f10030',opacity=.64)
    assert filled['color']['managedLayers'] and filled['color']['compatibility']==[]
    for mode in ('normal','screen','multiply'):
        row={**filled['state']['layers'][0],'mode':mode}
        filled=change(filled,patch={'layers':[row]})
        image=color.output(filled,0,space)
        assert np.array_equal(image[:,:32],original[:,:32])
        tile=color.output(filled,0,space,rect=[18,8,54,37])
        assert np.array_equal(image[8:45,18:72],tile)
        opts=exporting.options(filled,'psd',{'space':space,'includeOriginal':True})
        src_layer,base,over=exporting._psd_layers(filled,opts,image)
        assert np.array_equal(src_layer.pixels(),original)
        expected=base.pixels()
        assert np.array_equal(expected,original)
        pixels.blend(expected,over.pixels(),over.mask(),over.opacity,mode)
        assert np.array_equal(image,expected)
        assert color.sample(filled,58,20,0,space)['rgb16']==image[20,58].tolist()
    d=change(filled,'clear_mask')
    d=change(d,'stroke',stroke={'kind':'brush','points':[[15,18]],'radius':6})
    saved=color.output(d,0,space)
    held=change(d,'protect')
    assert held['state']['protection']['colorHead']==d['head']
    changed=change(held,patch={'tone':{'localEV':-1.2},'mask':{'invert':True}})
    result=color.output(changed,0,space)
    np.testing.assert_array_equal(result[18,15],saved[18,15])
    assert not np.array_equal(result[34,15],saved[34,15])
    np.testing.assert_array_equal(color.output(changed,0,space,rect=(7,10,16,16)),result[10:26,7:23])
    opts=exporting.options(changed,'psd',{'space':space})
    np.testing.assert_array_equal(exporting._psd_layers(changed,opts,result)[-1].pixels(),saved)
    path=exporting.save_image(changed,'tif',{'space':space})['path']
    np.testing.assert_array_equal(tifffile.imread(path),result)
    assert color.analyze(changed,space)['pixels']==chart.shape[0]*chart.shape[1]
    previous=change(changed,'undo')
    np.testing.assert_array_equal(color.output(previous,0,space),saved)


def test_float_stack_unbounded_patch_and_repair(chart,tmp_path):
    from app import media,icc,state,color,exporting,pixels
    a=chart.astype(np.float32)/26000.-.32
    file=tmp_path/'scene.tif'
    space='linear-rec2020'
    tifffile.imwrite(file,a,photometric='rgb',iccprofile=icc.builtin(space))
    d=state.get(state.add(media.import_master(file)))
    d=change(d,'stroke',stroke={'kind':'brush','points':[[11,11]],'radius':4})
    patch=np.full((21,21,3),[35000,500,8100],dtype=np.uint16)
    d=change(d,'patch',rect=[0,0,21,21],asset=media.put(patch))
    d=change(d,patch={'heal':{'spots':[[39,19,5]]}})
    image=color.output(d,0,space,depth=32)
    assert image.min()<0 and image.max()>1
    np.testing.assert_array_equal(image[:,55:],a[:,55:])
    np.testing.assert_array_equal(image[11,11],icc.convert(patch,'srgb',space,np.float32,'perceptual',True)[0,0])
    np.testing.assert_array_equal(pixels.render(d,0,linear=True),image)
    np.testing.assert_array_equal(pixels.render(d,0,(32,12,15,15),linear=True),image[12:27,32:47])
    path=exporting.save_image(d,'tif',dict(space=space,depth=32))['path']
    np.testing.assert_array_equal(tifffile.imread(path),image)
    assert np.isfinite(image).all()
    assert np.array_equal(a,media.array(d['meta']['info']['wide']))


def test_color_layer_and_final_protection(chart):
    from app import pixels,color
    d=change(document(chart),'stroke',stroke={'kind':'brush','points':[[25,15]],'radius':9})
    frozen=pixels.render(d,0)
    d=change(d,'protect')
    d=change(d,'clear_mask')
    d=change(d,patch={'tone':{'localEV':1.4,'localSat':32},'mask':{'invert':True}})
    d=change(d,'fill',color='#7c40ed')
    assert color.describe(d)['compatibility']==[] and color.describe(d)['managedLayers']
    layer=pixels.render(d,0)
    assert np.array_equal(layer[15,25],frozen[15,25])
    assert np.array_equal(layer[36,54],np.array([124,64,237])*257)
    assert np.array_equal(layer[10:29,6:77],pixels.render(d,rect=(6,10,71,19)))
