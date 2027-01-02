"""PP3 contract checks. No project, GUI or external service required."""
import math
import pytest
from app import rt_profile as pp, rt_preview


@pytest.mark.parametrize('patch',[
    {'exposure':-6}, {'temperature':5800.2}, {'green':math.nan},
    {'brightness':1.2}, {'saturation':True}, {'unknown':1},
    {'whiteBalance':'camera'}, {'lensMode':'file'}, {'lensCA':1},
    {'curve':[1,0,0,0,1]}, {'curve':[0,1]}, {'satCurve':[1,0,.5,1,1]},
    {'hueCurve':[1,1,0,.5,.5,0,.5,.5,.5]}, {'redCurve':[1,0,0,1,2]},
])
def test_bad_settings(patch):
    with pytest.raises(ValueError):pp.apply(pp.parse(''),patch)


@pytest.mark.parametrize('setting',sorted(pp.RAW_ONLY))
def test_rgb_excludes_raw_tools(setting):
    with pytest.raises(ValueError,match='RAW'):pp.apply(pp.parse(''),{setting:True},False)


@pytest.mark.parametrize('data',[
    '', '[Exposure]\nCurve=0;nan;', '[Exposure]\nCompensation=inf', '[Exposure]\nAuto=maybe',
    '[DEFAULT]\nAuto=on', '[Exposure]\nAuto=true\nAuto=false', '[Color Management]\nInputProfile=other.icc',
    '[RAW]\nDarkFrameAuto=true', '[RAW]\nFlatFieldFile=test.tif',
    '[LensProfile]\nLCPFile=foo.lcp', '[Film Simulation]\nClutFilename=file:///x',
    '[Crop]\nEnabled=true', '[Resize]\nEnabled=true', '[Framing]\nEnabled=true',
    '[X]\nPath=../x', '[X]\nA=\x00', '[X]\nA='+'Z'*(1024*1024),
],ids=lambda x:x[:36])
def test_invalid_import(data):
    with pytest.raises(ValueError):pp.validate_import(pp.parse(data))


def test_passthrough_and_activation():
    cfg=pp.parse('[Exposure]\nAuto=true\n[Channel Mixer]\nRed=1020;0;-20;\n[Unmanaged]\nText=50%')
    values={'exposure':.65,'temperature':5800,'shadows':14,'highlightCompression':16,
            'vibrance':12,'lumaNoise':13,'chromaNoise':17,'sharpenAmount':250,
            'vignetting':True,'hueCurve':[1,0,.5,.35,.35,.75,.4,.35,.35],
            'redCurve':[1,0,0,.5,.55,1,1]}
    cfg=pp.parse(pp.encode(pp.apply(cfg,values)))
    v=pp.read(cfg)
    assert all(v[k]==x for k,x in values.items())
    assert v['whiteBalance']=='Custom' and v['lensMode']=='lfauto' and not v['autoExposure']
    assert all(v[k] for k in ('vibranceEnabled','shadowEnabled','denoise','sharpen','hsvEnabled'))
    assert cfg.get('Color Management','OutputProfile')=='RTv4_Rec2020'
    assert cfg.get('Channel Mixer','Red')=='1020;0;-20;'
    assert cfg.get('Unmanaged','Text')=='50%'
    assert cfg.getboolean('RGB Curves','Enabled')
    assert not pp.read(pp.apply(cfg,{'shadows':8,'shadowEnabled':False}))['shadowEnabled']


def test_rt_fractional_control_round_trip_cache():
    cfg=pp.parse('[Exposure]\nCompensation=0.29999999999999999\nAuto=false\n')
    initial=pp.encode(pp.apply(cfg,{}))
    pp.apply(cfg,{'exposure':1.5})
    assert pp.encode(pp.apply(cfg,{'exposure':.3}))==initial


def test_rt_event_groups():
    a=pp.encode(pp.apply(pp.parse(''),dict(exposure=.1)))
    def changed(**kwargs):return pp.encode(pp.apply(pp.parse(a),kwargs))
    assert rt_preview.event(None,a)=='all'
    assert rt_preview.event(a,changed(exposure=.2))=='exposure'
    assert rt_preview.event(a,changed(temperature=5800))=='white'
    assert rt_preview.event(a,changed(shadows=15))=='shadows'
    assert rt_preview.event(a,changed(vibrance=10))=='vibrance'
    assert rt_preview.event(a,changed(temperature=5800,contrast=4))=='white'
    assert rt_preview.event(a,changed(shadows=5,contrast=4))=='exposure'
    assert rt_preview.event(a,changed(sharpenAmount=80,defringeRadius=2))=='detail'
    assert rt_preview.event(a,changed(lumaNoise=8))=='rgb'
    assert rt_preview.event(a,changed(demosaic='rcd'))=='all'


@pytest.mark.parametrize('profile',list(pp.PROFILES))
def test_bundled_profile(profile):
    cfg=pp.apply(pp.profile(profile),{})
    assert pp.read(cfg)['exposure']==0
    assert cfg.get('Color Management','OutputProfile')=='RTv4_Rec2020'
    if profile=='standard':
        assert pp.read(cfg)['curve'][0]==1
        assert pp.read(cfg)['lensMode']=='lfauto'
