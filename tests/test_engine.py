from pathlib import Path
import json,os,uuid,tempfile,shutil
import pytest
ROOT=Path(__file__).resolve().parents[1]
sandbox=Path(tempfile.mkdtemp(dir=ROOT/'.runtime'))
os.environ['PHOTOCORE_PROJECT']=str(sandbox/'Test.pcore')
from app.actions import *
from app.pixels import *
from app.state import *
@pytest.fixture(scope='module',autouse=True)
def project():
    yield
    shutil.rmtree(sandbox)
@pytest.fixture()
def d():
    k=uuid.uuid4().hex
    # Known RGB ramp with odd dimensions, >256 levels.
    src=np.tile(np.arange(1025,dtype='uint16')[None,:,None]*63,(641,1,3))
    a=put(src)
    add(dict(id=k,master=a,raw=False,w=1025,h=641,name='test.jpg'))
    return get(k)
def cmd(doc,op='edit',actor='agent',**kw):
    return apply(doc['meta']['id'],dict(op=op,base=doc['rev'],**kw),actor)
def test_tile_exact(d):
    p=dict(x=500,y=277,dx=15,dy=-7,r=133)
    d=cmd(d,patch=dict(tone=dict(ev=.2,contrast=2,vignette=12),points=[p]))
    img=render(d,0)
    assert np.array_equal(img[39:301,105:402],render(d,rect=(105,39,297,262)))
    assert not np.array_equal(img,render(d,0,source='original'))
def test_mask_lock(d):
    d=cmd(d,'stroke',stroke={'kind':'path','path':'M 400 100 L 460 100 C 460 125 460 160 460 200 L 400 200 Z'})
    d=cmd(d,'protect')
    d=cmd(d,'clear_mask')
    d=cmd(d,patch={'mask':{'invert':True}})
    d=cmd(d,'fill',color='#ff0000')
    img=render(d,0);src=render(d,0,source='original')
    assert np.array_equal(img[110:180,405:450],src[110:180,405:450])
    assert tuple(img[20,20])==(65535,0,0)
    with pytest.raises(Conflict):cmd(d,'unlock')
def test_stale_pause(d):
    modified=cmd(d,patch={'tone':{'ev':.7}},request='one')
    assert cmd(d,patch={'tone':{'ev':.7}},request='one')['rev']==1
    with pytest.raises(Conflict):cmd(d,patch={'tone':{'ev':.5}})
    with pytest.raises(Conflict):cmd(d,patch={'tone':{'ev':.8}},request='one')
    paused=cmd(modified,'pause','user')
    with pytest.raises(Conflict):cmd(paused,patch={'tone':{'ev':.2}})
    assert cmd(paused,'undo','user')['state']['tone']['ev']==0
def test_branch(d):
    d1=cmd(d,patch={'tone':{'sat':42}})
    back=cmd(d1,'undo');assert back['head']==d['head']
    forward=cmd(back,'redo');assert forward['head']==d1['head']
    branch=cmd(cmd(forward,'undo'),patch={'tone':{'sat':-37}})
    assert not branch['redo']
    assert cmd(branch,'goto',target=d1['head'])['state']['tone']['sat']==42
def test_stream(d):
    d=cmd(d,patch={'tone':{'ev':.75}})
    d=cmd(d,'ui',mode='append',text='## 下颌\n<PointEditor />')
    assert d['ui'][-1]['type']=='PointEditor' and d['state']['tone']['ev']==.75
    with pytest.raises(ValueError):cmd(d,'ui',text='<script />')
    with pytest.raises(ValueError):cmd(d,'ui',text='<Slider bind="bogus" />')
def test_export(d):
    p=export(d,'tif')['path']; data=tifffile.imread(p)
    assert data.shape==(641,1025,3) and len(np.unique(data))==1025
    for fmt in ('png','jpg'):assert export(d,fmt)['bytes']>0
def test_brush(d):
    d=cmd(d,'stroke',stroke={'kind':'brush','points':[[20,20],[42,20]],'radius':8})
    d=cmd(d,'stroke',stroke={'mode':'subtract','points':[[40,20]],'radius':5})
    mask=render(d,0,source='mask')
    assert mask[20,20]==65535 and mask[20,40]==0
def test_real_tile():
    p=ROOT/'.runtime/meta2.json'
    if not p.exists():pytest.skip('no local fixtures')
    meta=json.loads(p.read_text())
    src=ROOT/'data/Studio.pcore/objects'/(meta['master']+'.npy')
    if not src.exists():pytest.skip('not seeded')
    os.link(src,blob(meta['master']))
    d=get(add(meta))
    d=cmd(d,patch=dict(tone=dict(ev=.23),points=[dict(x=2400,y=3700,dx=12,dy=4,r=170)]))
    small=render(d,rect=[2100,3400,640,640])
    full=render(d,0)
    assert np.array_equal(small,full[3400:4040,2100:2740])
    assert filehash(Path(meta['path']))==meta['hash']


def test_lut_identity_and_red_order(d):
    from app.looks import read_cube
    import itertools
    values=list(itertools.product((0,1),repeat=3))
    def read(rev):
        text='LUT_3D_SIZE 2\n'+'\n'.join(f'{1-r if rev else r} {g} {b}' for b,g,r in values)
        return read_cube(text.encode())
    original=render(d,0)
    a=cmd(d,patch={'look':dict(asset=read(False),name='identity')})
    assert np.array_equal(render(a,0),original)
    b=cmd(a,patch={'look':dict(asset=read(True),name='swap')})
    assert np.array_equal(render(b,0)[:,:,0],65535-original[:,:,0])
    with pytest.raises(ValueError):read_cube(b'LUT_3D_SIZE 3\n1 2 3\n')
    for kind in ['negative','chrome','silver']:
        f=cmd(b,op='film',kind=kind)
        assert not np.array_equal(render(f,0),original)
        assert np.array_equal(render(f,0)[10:20,33:111],render(f,rect=(33,10,78,10)))
        b=cmd(f,'undo')
def test_candidate_roi(d):
    from app.bundle import prepare
    d=cmd(d,'stroke',stroke={'kind':'polygon','points':[[25,25],[80,45],[40,90]]})
    orig=render(d,0)
    bundle=prepare(d,d['rev'],[0,0,120,120])
    with Image.open(bundle['transparent_edit_mask']) as m:
        assert m.getpixel((0,0))[3]==255 and m.getpixel((40,45))[3]==0
    with pytest.raises(ValueError):cmd(d,'patch',asset=put(np.full((51,60,3),65535,'uint16')),rect=bundle['rect'],resize=True)
    d2=cmd(d,'patch',asset=put(np.full((60,60,3),65535,'uint16')),rect=bundle['rect'],resize=True)
    m=render(d2,0,source='mask')
    out=render(d2,0)
    assert np.array_equal(out[m==0],orig[m==0])
    assert (out[45,40]==65535).all()
    with pytest.raises(Conflict):prepare(d2,d['rev'])
    assert export(d2,'alpha')['bytes'] and export(d2,'cutout')['bytes']
def test_panel_does_not_invalidate_pixels(d):
    d=cmd(d,patch={'points':[dict(x=55,y=55,r=30)]})
    d2=cmd(d,'ui',mode='replace',text='<Slider bind="points.0.dx" min="-12" max="12" />')
    assert d2['visual']==d['visual'] and d2['head']==d['head'] and d2['rev']==d['rev'] and d2['panelRev']==d['panelRev']+1
    d3=cmd(d2,patch={'points':[dict(x=55,y=55,r=30,dx=12)]})
    assert d3['visual']!=d2['visual']
def test_codex_panel_for_link_catalog_and_existing_doc(tmp_path,monkeypatch):
    from fastapi.testclient import TestClient
    from app import server
    import mcp_bridge as bridge
    photo=tmp_path/'sample.tif'
    tifffile.imwrite(photo,np.zeros((64,64,3),dtype='uint8'),photometric='rgb')
    monkeypatch.setattr(server.live,'enabled',True)
    with TestClient(server.app,base_url=server.live.url,headers={'X-Agent':server.APIKEY}) as client:
        def request(path,body=None):
            response=client.get('/api/'+path) if body is None else client.post('/api/'+path,json=body)
            response.raise_for_status()
            return response.json()
        monkeypatch.setattr(bridge.s,'request',request)
        linked=bridge.pc_link(str(photo))
        doc=linked['id']
        panel={'placement':'right','target':{'type':'browser','url':server.live.url+'?doc='+doc}}
        assert linked['codexPanel']==panel
        bridge.s.index(tmp_path)
        source=bridge.pc_catalog(folder=str(tmp_path))['items'][0]
        assert bridge.pc_open(source['id'])['codexPanel']==panel
        for compact in (False,True):
            assert bridge.pc_get(doc,compact)['codexPanel']==panel
        assert all('codexPanel' not in row for row in bridge.pc_docs())
        client.headers['X-PC-Auto-UI']='0'
        assert 'codexPanel' not in bridge.pc_get(doc)
        assert 'codexPanel' not in bridge.pc_link(str(photo))
        assert 'codexPanel' not in bridge.pc_open(source['id'])

def test_catalog_and_stale(d):
    from app import library
    folder=sandbox/'Samples'
    folder.mkdir()
    p=folder/'照片.tif'
    tifffile.imwrite(p,render(d,0),photometric='rgb')
    before=len(catalog())
    assert library.scan(folder)['count']==1
    item=library.listing(q='照片')['items'][0]
    assert library.thumb(item['id'])[:2]==b'\xff\xd8'
    assert len(catalog())==before
    new=library.select(item['id'])
    assert new['meta']['name']=='照片.tif' and new['rev']==0
    p.write_bytes(b'changed')
    with pytest.raises(Conflict):library.locate(item['id'])

def test_transparent_candidate(d):
    src=sandbox/'candidate.png'
    a=np.zeros((60,60,4),'uint8')
    a[:,:,:3]=[200,1,2]
    a[20:40,20:40,3]=255
    Image.fromarray(a).save(src)
    with pytest.raises(ValueError):decode(src)
    d=cmd(d,patch=dict(mask=dict(invert=True)))
    original=render(d,0)
    d=cmd(d,'patch',asset=put(decode(src,allow_alpha=True)),rect=[10,10,60,60])
    result=render(d,0)
    assert tuple(result[35,35])==(200*257,257,514)
    assert np.array_equal(result[14,14],original[14,14])
    assert np.count_nonzero(np.any(original!=result,axis=2))==400

def proposal():
    grid=np.zeros((11,17,2),'float32')
    grid[:,:,0]=4
    return dict(title='自由设计',controls=[
        dict(id='slant',label='斜向轮廓',value=.8,pulls=[
            dict(x=220,y=200,r=95,ry=140,dx=12,dy=-4,angle=17,power=2),
            dict(x=310,y=220,r=105,ry=87,dx=-11,dy=5,angle=-20,power=4)]),
        dict(id='grid',label='自定义场',value=1,fields=[dict(asset=put(grid),rect=[400,100,200,180])])],
        pins=[dict(x=220,y=200,r=25,ry=50,core=.8,angle=15)])
def test_agent_motion(d):
    original=render(d,0)
    d1=cmd(d,'design',plan=proposal(),panel='<WarpEditor />\n<Slider bind="warp.slant" />\n<WarpDifference />')
    assert d1['ui'][1]['label']=='斜向轮廓'
    out=render(d1,0)
    assert np.array_equal(out[200,220],original[200,220])
    assert np.array_equal(out[161,470],original[161,466])
    assert not np.array_equal(out[150:220,240:320],original[150:220,240:320])
    assert np.array_equal(out[:25],original[:25])
    assert np.array_equal(out[123:366,234:522],render(d1,rect=(234,123,288,243)))
    assert render(d1,0,source='warp_diff').max()>0
    d2=cmd(d1,patch={'values':{'slant':0,'grid':0}})
    assert np.array_equal(render(d2,0),original)
    d3=cmd(d2,'undo')
    assert d3['state']['warp']==d1['state']['warp']
    assert np.array_equal(render(cmd(d3,patch={'warpEnabled':False}),0),original)
def test_scope_frozen_and_invert(d):
    m=cmd(d,'stroke',stroke={'kind':'polygon','points':[[411,50],[523,50],[523,280],[411,280]]})
    original=render(m,0)
    s=cmd(m,'design',plan=proposal(),scope='inside')
    s=cmd(s,'clear_mask')
    image=render(s,0)
    assert np.array_equal(image[152,455],original[152,451])
    assert np.array_equal(image[:,:400],original[:,:400])
    assert np.array_equal(image[:,550:],original[:,550:])
    s=cmd(s,'undo')
    s=cmd(s,'design',plan=proposal(),scope='outside')
    assert np.array_equal(render(s,0)[152,455],original[152,455])
    assert not np.array_equal(render(s,0)[152,551],original[152,551])
def test_free_design_validation(d):
    from app.warp import upload
    bad=proposal();bad['controls'][1]['id']='slant'
    with pytest.raises(ValueError):cmd(d,'design',plan=bad)
    with pytest.raises(ValueError):upload(np.full((8,8,2),np.nan,'float32'))
    with pytest.raises(ValueError):cmd(d,'design',plan=proposal(),scope='inside')
    with pytest.raises(ValueError):cmd(d,'design',plan=proposal(),panel='<Slider bind="warp.ghost" />')
    assert get(d['meta']['id'])['rev']==0
    d1=cmd(d,'design',plan=proposal())
    with pytest.raises(ValueError):cmd(d1,patch={'values':{'slant':2}})
    with pytest.raises(Conflict):cmd(d,'design',plan=proposal())
    locked=cmd(d1,'pause','user')
    with pytest.raises(Conflict):cmd(locked,'design',plan=proposal())
def test_compute_match(d,monkeypatch):
    from app import compute
    d=cmd(d,'design',plan=proposal())
    d=cmd(d,'film',kind='negative')
    d=cmd(d,patch={'tone':dict(ev=.2,contrast=3,localEV=.07),'mask':{'invert':True}})
    d=cmd(d,'fill',color='#fedcab',opacity=.31)
    monkeypatch.setenv('PHOTOCORE_DEVICE','cpu')
    expected=render(d,0)
    assert np.array_equal(expected[100:193,160:321],render(d,rect=(160,100,161,93)))
    monkeypatch.setenv('PHOTOCORE_DEVICE','gpu')
    got=render(d,0)
    if compute.status()['backend']!='OpenCL':
        if os.getenv('PHOTOCORE_REQUIRE_GPU')=='1':pytest.fail(str(compute.status()))
        assert np.array_equal(got,expected);pytest.skip('OpenCL absent, verified CPU fallback')
    delta=np.abs(expected.astype('int32')-got.astype('int32'))
    assert delta.max()<=3 and delta.mean()<.1
    assert np.array_equal(got[123:300,161:532],render(d,rect=(161,123,371,177)))
def test_fallback_after_device_error(d,monkeypatch):
    from app import compute
    monkeypatch.setenv('PHOTOCORE_DEVICE','cpu')
    d=cmd(d,'design',plan=proposal())
    baseline=render(d,0)
    class Broken:
        def run(self,*args):raise RuntimeError('test unavailable')
    monkeypatch.setattr(compute,'_backend',Broken())
    monkeypatch.setattr(compute,'_status',dict(compute._status,fallback=''))
    monkeypatch.setenv('PHOTOCORE_DEVICE','gpu')
    assert np.array_equal(baseline,render(d,0))
    assert compute.status()['backend']=='CPU' and compute.status()['fallback']=='test unavailable'

@pytest.mark.parametrize('device',['cpu','gpu'])
def test_sparse_motion_bounds(d,device,monkeypatch):
    from app.warp import compile_motion
    monkeypatch.setenv('PHOTOCORE_DEVICE',device)
    plan=proposal()
    grid=plan['controls'][1]
    grid['fields'].append(dict(asset=grid['fields'][0]['asset'],rect=[500,200,115,101]))
    plan['controls']=[grid]
    doc=cmd(d,'design',plan=plan)
    compiled=lambda roi:compile_motion(doc['state'],doc['meta'],1025,641,roi)[-1]
    ox,oy,data=compiled((0,0,1025,641))
    assert (ox,oy,data.shape)==(400,100,(201,215,2))
    assert compiled((0,0,400,100)) is None
    full=render(doc,0)
    for x,y,dx in ((399,154,0),(400,154,4),(499,200,4),(500,200,8),(599,279,8),(600,280,4),(614,300,4),(615,301,0)):
        assert full[y,x,0]==(x-dx)*63
    for x,y,w,h in ((200,0,205,150),(510,214,80,55),(611,296,50,52),(40,30,80,100)):
        assert np.array_equal(full[y:y+h,x:x+w],render(doc,rect=(x,y,w,h)))

from app import bridge,designer

def intent(d,kind='panel'):
    return dict(id=uuid.uuid4().hex,client='unit-test',kind=kind,doc=d['meta']['id'],rev=d['rev'],tool='tone',prompt='warm')

def test_isolated_panel_turn(d):
    key=d['meta']['id']
    job,_=bridge.enqueue(intent(d))
    lease=bridge.claim('panel',job['id'])
    assert bridge.claim('panel',job['id']) is None
    desc=designer.describe(d,lease)
    assert all(k not in json.dumps(desc) for k in [key,d['state']['master'],lease['lease'],'test.jpg'])
    panel=designer.compile_panel(d,dict(pads=[dict(x='tone.temp',y='tone.ev',label=dict(zh='光',en='Light'))],sliders=['tone.sat'],overlay=False))
    latest=cmd(d,patch={'tone':{'ev':.75}})
    assert bridge.finish(job['id'],lease['lease'],panel=panel)['status']=='done'
    saved=get(key)
    assert saved['rev']==latest['rev'] and saved['visual']==latest['visual']
    assert len(history(key))==2 and saved['scenes'][0]['nodes'][2]['by']=='tone.ev'
    assert saved['ui'][0]['bind']=='tone.sat'
    assert 'lease' not in bridge.recent(key)[0]
    with pytest.raises(Conflict):bridge.finish(job['id'],lease['lease'],panel=panel)

def test_stale_panel(d):
    a,_=bridge.enqueue(intent(d))
    lease=bridge.claim('panel',a['id'])
    b,_=bridge.enqueue(intent(d))
    with pytest.raises(Conflict):bridge.finish(a['id'],lease['lease'],panel={'text':'## Old'})
    lease=bridge.claim('panel',b['id'])
    newer=cmd(d,'ui',text='## Manual')
    assert bridge.finish(b['id'],lease['lease'],panel={'text':'## Old'})['status']=='superseded'
    assert get(b['doc'])['panelText']=='## Manual'
    c,_=bridge.enqueue(intent(newer))
    lease=bridge.claim('panel',c['id'])
    cmd(newer,'reset')
    assert bridge.finish(c['id'],lease['lease'],panel={'text':'## Old'})['status']=='superseded'

def test_canvas_constraints(d):
    scene=json.loads((ROOT/'examples/panels/tone.json').read_text(encoding='utf8'))
    checked=bridge.validate_scenes(d,[scene])
    assert checked[0]['nodes'][-1]['stepY']==.05
    for attack in [{'bx':'__proto__.x'},{'sx':0},{'bx':'layers.1.opacity'},{'by':'tone.temp'},{'minY':-900},{'sx':float('nan')},{'html':'<b>'}]:
        copy=json.loads(json.dumps(scene))
        copy['nodes'][-1].update(attack)
        with pytest.raises(ValueError):bridge.validate_scenes(d,[copy])
    scene['shapes'][0]['points']=[0,5000]
    with pytest.raises(ValueError):bridge.validate_scenes(d,[scene])

def test_edit_lease(d):
    item=intent(d,'edit')
    a,created=bridge.enqueue(item)
    assert created and not bridge.enqueue(item)[1]
    with pytest.raises(Conflict):bridge.enqueue(dict(item,prompt='different'))
    lease=bridge.claim('edit',a['id'])
    assert bridge.finish(a['id'],lease['lease'],'renew')['status']=='running'
    with pytest.raises(Conflict):bridge.finish(a['id'],'bad')
    operation=dict(event=lease,patch={'tone':{'ev':1.5}})
    bridge.finish(a['id'],status='cancelled')
    with pytest.raises(Conflict):cmd(d,**operation)
    assert get(item['doc'])['rev']==d['rev']
    new,_=bridge.enqueue(intent(d,'edit'))
    lease=bridge.claim('edit',new['id'])
    with pytest.raises(ValueError):cmd(d,event=lease,patch={'tone':{'ev':200}})
    assert bridge.recent(item['doc'])[0]['status']=='running'
    edited=cmd(d,event=lease,patch={'tone':{'ev':1}})
    assert edited['rev']==d['rev']+1
    assert bridge.recent(item['doc'])[0]['status']=='done'

def test_lease_recovery_and_pause(d):
    a,_=bridge.enqueue(intent(d))
    first=bridge.claim('panel',a['id'])
    with db(True) as c:c.execute("update inbox set expires=0 where id=?",(a['id'],))
    second=bridge.claim('panel',a['id'])
    with pytest.raises(Conflict):bridge.finish(a['id'],first['lease'],panel={'text':'## Stale'})
    cmd(d,'pause',actor='user')
    assert bridge.finish(a['id'],second['lease'],panel={'text':'## Paused'})['status']=='superseded'
    assert get(a['doc'])['panelRev']==0
