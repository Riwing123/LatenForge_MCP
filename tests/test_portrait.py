"""The catalog is the contract between portrait.ts and app.bridge."""
from collections import Counter
import json
import re

import pytest

from app import portrait
from app.portrait_calibration import CATALOG, suggest
from app.portrait_geometry import PATHS, anchor_pixels


def choice(uid, value, side='both', direction='增强'):
    f = portrait.FEATURES[uid]
    return dict(group=f['group'], label=f['label'], value=value, side=side, direction=direction)


def test_catalog_coverage_and_controls():
    features = list(portrait.FEATURES.values())
    assert portrait.VERSION == 4 and CATALOG['version'] == 3
    assert len(features) == len(portrait.lookup()['index']) == 148
    assert Counter(f['category'] for f in features) == dict(face=63, mouth=16, skin=46, body=23)
    assert Counter(f['mode'] for f in features) == dict(single=38, multi=23, detail=87)
    assert sum('ends' in f for f in features) == 47
    assert portrait.FEATURES['face.taper']['ends'] == ['外扩','内收']
    assert sum(bool(f.get('paired')) for f in features) == 24
    assert len({(f['category'], f['page'], f['label']) for f in features}) == 148
    assert len({f['goal'] for f in features}) == 148
    assert len({f['strategy'] for f in features}) == 148
    for k in ('locate', 'scope', 'strength', 'lock', 'check'):
        assert len({f['technical'][k] for f in features}) == 148
    assert len({f['legacy'] for f in features if 'legacy' in f}) == 9


def test_picker_data_does_not_ship_the_agent_guide():
    controls = portrait._CONTROLS
    assert set(controls) == {'categories', 'groups'}
    for group in controls['groups']:
        assert set(group) == {'category', 'page', 'name', 'mode', 'items'}
        for item in group['items']:
            assert set(item) <= {'id', 'label', 'paired', 'ends', 'legacy'}


@pytest.mark.parametrize('uid', portrait.FEATURES)
def test_definition_and_range(uid):
    f = portrait.FEATURES[uid]
    cal = f['calibration']
    assert cal == CATALOG['features'][uid]
    assert 0 < f['at100'] == cal['at100'] <= cal['base'] == portrait._GUIDE['features'][uid]['at100']
    assert 0 < cal['p10p90'][0] <= cal['radius'] <= cal['p10p90'][1]
    assert cal['measure'] and cal['basis'] and cal['mode'] in ('motion','appearance')
    assert cal['evidence'] in ('projection','proxy','local')
    assert cal['images'] >= cal['test']+cal['train'] and cal['test'] > 0 and cal['train'] >= 20
    for option in cal.get('conditions',{}).values():
        assert 20 <= option['n'] <= cal['train']
        assert 0 < option['at100'] <= f['at100'] and 0 < option['radius'] <= cal['radius']
    assert re.fullmatch(r'[a-z]+\.[a-z_]+', uid)
    assert all(f[k].strip() for k in ('goal', 'measure', 'strategy', 'protect', 'when'))
    assert f['unit'] in ('%', '°', 'L*', 'a*', 'b*') and 0 < f['at100'] <= 100
    assert portrait.lookup(uid)['features'] == [f]
    tech = f['technical']
    assert tech['operation'] in ('warp', 'light', 'color', 'texture', 'mixed', 'repair')
    fields = ('locate', 'scope', 'direction', 'strength', 'lock', 'check')
    assert all(tech[k].strip() for k in fields) and 'q' in tech['strength']
    if tech['operation'] not in ('warp', 'mixed'):
        assert 'Δxy=0' in tech['direction']
    description = ' '.join(tech[k] for k in fields)
    assert tech['mediapipe'] and tech['mediapipe'].keys() <= {'face', 'pose'}
    for prefix, model, limit in [('F', 'face', 478), ('P', 'pose', 33)]:
        references = re.findall(prefix + r'(\d+(?:/\d+)*)', description)
        ids = sorted({int(i) for group in references for i in group.split('/')})
        assert ids == tech.get('primaryMediapipe',tech['mediapipe']).get(model, [])
        combined = set(ids)
        for branch in tech.get('branches', ()):
            combined.update(branch['technical']['mediapipe'].get(model, []))
        assert sorted(combined)==tech['mediapipe'].get(model, [])
        assert all(0 <= i < limit for i in combined)
    geometry = portrait.lookup(uid)['geometry']
    assert set(geometry) & {'face', 'pose'} == set(tech['mediapipe'])
    assert set(geometry.get('face', {}).get('paths', {})) == set(tech.get('paths', ()))
    assert portrait.lookup(f["group"] + ' · ' + f["label"])['features'] == [f]
    assert f['mode'] == 'detail' or ('ends' not in f and not f.get('paired'))
    if 'ends' in f:
        assert len(f['ends']) == len(set(f['ends'])) == 2
    assert portrait.guidance([choice(uid, 0)], 'jaw') is None
    for value in ([-100, -35, 35, 100] if 'ends' in f else [1, 35, 100]):
        direction = f['ends'][int(value > 0)] if 'ends' in f else '增强'
        side = 'left' if f.get('paired') else 'both'
        guide = portrait.guidance([choice(uid, value, side, direction)])
        assert guide['source'] == 'enqueue' and list(guide['features']) == [uid]
        assert guide['features'][uid]['technical'] == tech and guide['geometry'] == geometry
        assert guide['features'][uid]['calibration'] == cal
        assert not guide['overlaps'] and not guide['unmatched']
        q = f['at100'] * value / (10000 if f['unit'] == '%' else 100)
        assert guide['selections'] == [dict(index=0, id=uid, side=side, direction=direction,
                                             strength=abs(value), reference=pytest.approx(f['at100']*abs(value)/100),
                                             q=pytest.approx(q))]
        selected = guide['selections'][0]
        assert suggest(guide, selected, scale_px=300, free_px=1000)['q'] == pytest.approx(q)
        assert suggest(guide, selected, scale_px=300, free_px=0)['q'] == 0
        if 'ends' in f:
            assert portrait.guidance([choice(uid, value, side)]) == guide
    if 'legacy' in f:
        old = portrait.guidance([], f['legacy'])
        assert old['selections'][0]['id'] == uid and old['selections'][0]['strength'] is None
        assert old['selections'][0]['reference'] is None and old['selections'][0]['index'] is None
        assert old['selections'][0]['q'] is None
        assert suggest(old, old['selections'][0], scale_px=300, free_px=100)['q'] is None


def test_mediapipe_topology():
    from mediapipe.tasks.python.vision.face_landmarker import FaceLandmarksConnections
    from mediapipe.tasks.python.vision.pose_landmarker import PoseLandmark
    groups = dict(oval='FACE_OVAL', lip='LIPS', eye='RIGHT_EYE LEFT_EYE',
                  iris='RIGHT_IRIS LEFT_IRIS', brow='RIGHT_EYEBROW LEFT_EYEBROW', nose='NOSE')
    assert groups.keys() == PATHS.keys()
    for name, categories in groups.items():
        expected = {tuple(sorted((edge.start, edge.end))) for category in categories.split()
                    for edge in getattr(FaceLandmarksConnections, 'FACE_LANDMARKS_' + category)}
        edges = [tuple(sorted(pair)) for path in PATHS[name] for pair in zip(path, path[1:])]
        assert set(edges) == expected and len(edges) == len(expected), name
    for key, i in [('SHOULDER', 11), ('ELBOW', 13), ('WRIST', 15),
                   ('HIP', 23), ('KNEE', 25), ('ANKLE', 27), ('HEEL', 29), ('FOOT_INDEX', 31)]:
        assert PoseLandmark['LEFT_' + key].value == i
        assert PoseLandmark['RIGHT_' + key].value == i + 1


def test_anchor_pixels_single_person_and_missing_cues():
    query = portrait.lookup('eye.pupil')
    face = [(0.25, 0.75)] * 468
    face[33] = (float('nan'), 0)
    face[133] = None
    face[155] = (1, .5)
    face[263] = (-.1, .5)
    face[362] = (None, None)
    face[373] = []
    points = anchor_pixels(query, face=face, size=(1200, 800), normalized=True)
    assert list(points) == ['face'] and points['face']['points'][234] == (300, 600)
    assert points['face']['missing'] == [33, 133, 155, 263, 362, 373, 469, 470, 471, 472, 474, 475, 476, 477]
    both = portrait.guidance([choice('eye.pupil', 20), choice('body.leg_length', 30)])
    pixels = anchor_pixels(both, face=[(300, 600)] * 478, pose=[(310, 20)] * 33, size=(1200, 800))
    assert pixels['face']['points'][477] == points['face']['points'][234]
    assert pixels['pose']['points'][27] == (310, 20)
    assert not pixels['face']['missing'] and not pixels['pose']['missing']
    assert not anchor_pixels(both, size=(1200, 800))['pose']['points']
    with pytest.raises(ValueError):
        anchor_pixels(query, size=(0, 800))


def test_geometry_units_and_explicit_direction():
    guide = portrait.guidance([choice('face.jaw_width', 40, 'left', '收窄'),
                               choice('eye.tilt', 50), choice('tone.cool', 50)])
    jaw, tilt, cool = guide['selections']
    assert jaw['reference'] == .932 and jaw['q'] * 500 == pytest.approx(-4.66)
    assert tilt['direction'] == '眼尾上扬' and tilt['q'] == .905
    assert cool['q'] == 1.19 and 'Δb*=−q' in guide['features']['tone.cool']['technical']['strength']
    assert 'motion' in guide['geometry'] and 'appearance' in guide['geometry']
    assert 'motion' not in portrait.lookup('tone.cool')['geometry']


def test_local_calibration_is_optional_scoped_and_signed():
    guide = portrait.guidance([choice('eye.tilt',-50,'right'),choice('tone.cool',50)])
    before = json.dumps(guide)
    tilt, cool = guide['selections']
    assert set(guide['geometry']['calibration']['ratios']) == {'eye'}
    args = dict(scale_px=100,free_px=55,conditions=['smiling','uneven'],ratios={'eye':.18})
    result = suggest(guide,tilt,**args)
    assert result['matched'] == ['eyeLow','smiling','uneven']
    assert result['q'] == -.655 and result['radius_px'] == pytest.approx(12.256)
    assert suggest(guide,tilt,scale_px=100,free_px=60,conditions=['oblique'],
                   ratios={'eye':.18})['matched'] == []
    near = suggest(guide,tilt,scale_px=100,free_px=4,peak_px=3)
    assert near['radius_px'] == 3.2 and near['q'] == pytest.approx(-.905*.35*3.2/4.5)
    assert suggest(guide,cool,**args)['q'] == 1.19
    assert json.dumps(guide) == before
    with pytest.raises(ValueError):
        suggest(guide,cool,**args,peak_px=2)
    with pytest.raises(ValueError):
        suggest(guide,tilt,scale_px=0,free_px=10)


def test_fit_only_uses_training_groups():
    from scripts.portrait_study.fit import estimate
    uid = 'face.jaw_width'
    def observation(group, held, width):
        return dict(group=group,test=held,tags=[],features={uid:['J','jaw',width,.01,1]})
    a = observation('a',False,.1)
    b = observation('b',False,.15)
    test = observation('c',True,.08)
    result, metrics = estimate(uid,[a,b,test])
    # Extra views of a single person do not overweight that person.
    changed, _ = estimate(uid,[a,a,a,b,observation('c',True,.01)])
    assert changed['radius'] == result['radius'] and changed['at100'] == result['at100']
    assert result['train'] == 2 and result['test'] == metrics['testImages'] == 1


def test_scoped_labels_sides_and_no_silent_guess():
    assert {f['id'] for f in portrait.lookup('经典')['features']} == {'style.classic', 'figure.classic'}
    assert {f['id'] for f in portrait.lookup('大小')['features']} == {'nose.size','eye.size','mouth.size'}
    assert not portrait.lookup('无此选项')['features']
    unknown = dict(choice('eye.size', 50), group='别组 · 眼睛')
    choices = [choice('style.youthful', 35), choice('eye.size', -15, 'left'),
               choice('eye.size', 25, 'right'), choice('eye.height', 40, 'right'),
               choice('nose.size', 0), unknown, choice('lip.full', 21, direction='缩小')]
    original = json.dumps(choices)
    guide = portrait.guidance(choices, 'jaw')
    assert json.dumps(choices) == original
    assert set(guide['features']) == {'style.youthful','eye.size','eye.height'}
    assert guide['unmatched'] == [5, 6] and guide['overlaps'] == [[2, 3]]
    assert [s['reference'] for s in guide['selections']] == [1.4, 1.2, 2, 4.8]
    assert [s['direction'] for s in guide['selections']] == ['增强','缩小','放大','拉长']
    assert not portrait.guidance([unknown], 'jaw')
    assert not portrait.guidance([], '无此预设')
    assert not portrait.guidance([])


def test_combinations_share_a_side_without_merging_independent_edits():
    choices = [choice('ratio.eye_gap', -35), choice('eye.spacing', -25, 'left'),
               choice('eye.spacing', 50, 'right'), choice('retouch.fold_shadow', 35),
               choice('lines.nasolabial', 15), choice('volume.nasolabial', 20)]
    guide = portrait.guidance(choices)
    assert guide['overlaps'] == [[0, 1], [0, 2], [3, 4, 5]]
    assert [s['index'] for s in guide['selections']] == list(range(6))
    assert len(guide['features']) == 5
    # Explicit directions from older clients take precedence over the numeric sign.
    assert portrait.guidance([choice('eye.width', 35, direction='收窄')])['selections'][0]['direction'] == '收窄'


def test_older_service_uses_only_bundled_data_on_claim(monkeypatch):
    from photocore import Studio
    old = dict(portrait=[dict(group='修脸 · 眼睛', label='眼宽', value=-25)],
               photoGuidance={'instructions': 'saved', 'aesthetics': {'text': 'keep'}})
    client = Studio()
    monkeypatch.setattr(client, 'request', lambda path, body: old)
    assert client.next_event(kind='panel') is old
    result = client.next_event()
    snapshot = result['photoGuidance']
    guide = snapshot['portraitGuide']
    assert guide['source'] == 'claim' and guide['selections'][0]['direction'] == '收窄'
    assert old['photoGuidance'] == {'instructions': 'saved', 'aesthetics': {'text': 'keep'}}
    assert snapshot['aesthetics'] == old['photoGuidance']['aesthetics']
    frozen = {'source': 'enqueue', 'version': 123, 'features': {}}
    old['photoGuidance']['portraitGuide'] = frozen
    assert client.next_event()['photoGuidance']['portraitGuide'] is frozen
    monkeypatch.setattr(client, 'request', lambda path, body: None)
    assert client.next_event() is None


def test_all_reviews_have_scoped_measurements_and_no_recursive_styles():
    from app.portrait_plan import REVIEW, OPTIONS
    assert REVIEW.keys()==portrait.FEATURES.keys()
    assert len({r['limit'] for r in REVIEW.values()})==148
    assert len({r['scope'] for r in REVIEW.values()})==148
    for uid,f in portrait.FEATURES.items():
        tech=f['technical']
        assert REVIEW[uid]['scope'] in tech['scope']
        assert REVIEW[uid]['limit']==tech['limit'] and tech['limit'] in tech['strength']
        guide=portrait.guidance([choice(uid,35)])
        assert len(guide['targets'])==len(OPTIONS.get(uid,()))
        for b in tech.get('branches',()):
            assert 'branches' not in b['technical']
            assert b['calibration']==CATALOG['features'][b['id']]
            assert b['technical']['limit']==REVIEW[b['id']]['limit']
            for model,ids in b['technical']['mediapipe'].items():
                assert set(ids)<=set(tech['mediapipe'][model])
            q=b['gain']*.35*b['at100']/(100 if b['unit']=='%' else 1)
            s=guide['selections'][0]
            args=dict(scale_px=200,free_px=500,component=b['id'])
            assert suggest(guide,s,**args)['q']==pytest.approx(q,abs=1e-8)
            assert suggest(guide,s,**args,visibility=0)['q']==0
            assert suggest(guide,s,**args,remaining=0)['q']==0


def test_style_proposals_are_independent_scoped_and_unit_correct():
    g=portrait.guidance([choice('style.bold',35),choice('brow.tilt',-15,'left')])
    args=dict(scale_px=400,free_px=300,conditions=['dense_brow'])
    selection=g['selections'][0]
    assert selection['q']==.0525
    assert suggest(g,selection,**args)['q']==0
    assert suggest(g,selection,**args,component='brow.tilt',side='left')['q']==0
    right=suggest(g,selection,**args,component='brow.tilt',side='right')
    assert right['unit']=='°' and right['q']==.3388
    assert suggest(g,selection,**args,component='face.jaw_edge')['q']==.04095
    assert suggest(g,selection,**args,component='nose.natural',visibility=.5,remaining=.01)['q']==.01
    with pytest.raises(ValueError):
        suggest(g,selection,**args,component='eye.pupil')
    with pytest.raises(ValueError):
        suggest(g,selection,**args,visibility=1.5)
    for uid,condition,other in [('style.youthful','short_chin','volume.mid'),('style.fresh','flat_brow','face.jaw_edge')]:
        g=portrait.guidance([choice(uid,35)])
        s=g['selections'][0]
        args['conditions']=[condition]
        assert suggest(g,s,**args)['q']==0
        assert suggest(g,s,**args,component=other)['q']>0
    pink=portrait.guidance([choice('tone.rose',40)])
    assert pink['features']['tone.rose']['unit']=='a*'
    assert suggest(pink,pink['selections'][0],**args,component='retouch.brighten')['unit']=='L*'
    smile=portrait.guidance([choice('mouth.expression',-50)])
    assert all(t['q']<0 for t in smile['targets'])
    assert all(t['q'] is None for t in portrait.guidance([], '修脸 · 脸型 · 英气')['targets'])
