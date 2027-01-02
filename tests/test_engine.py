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
    # A failed render can leave a memmap in a request traceback cycle on Windows.
    import gc
    gc.collect()
    shutil.rmtree(sandbox)
@pytest.fixture()
def d():
    k=uuid.uuid4().hex
    # Known RGB ramp with odd dimensions, >256 levels.
    src=np.tile(np.arange(1025,dtype='uint16')[None,:,None]*63,(641,1,3))
    path=sandbox/'test.tif'
    if not path.exists():tifffile.imwrite(path,src,photometric='rgb')
    add({**import_master(path),'id':k,'name':'test.jpg'})
    return get(k)
def cmd(doc,op='edit',actor='agent',**kw):
    return apply(doc['meta']['id'],dict(op=op,base=doc['rev'],**kw),actor)
def test_tile_exact(d):
    p=dict(x=500,y=277,dx=15,dy=-7,r=133)
    d=cmd(d,patch=dict(develop=dict(exposure=.2,contrast=2,shadows=12),points=[p]))
    img=render(d,0)
    assert np.array_equal(img[39:301,105:402],render(d,rect=(105,39,297,262)))
    assert not np.array_equal(img,render(d,0,source='original'))

def test_draft_proxy_never_replaces_exact_display(monkeypatch):
    from app import media
    rng=np.random.default_rng(43)
    source=rng.random((249,2025,3),dtype=np.float32)
    key=media.display_key(put(source))
    # Simulate a master above the memory budget, but a cached fit bitmap.
    monkeypatch.setattr(media,'_view_limit',248*1800*6)
    fit=media.proxy(key,1800)
    draft=media.proxy(key,384,draft=True)
    assert np.array_equal(draft,cv.resize(fit,size_fit(2025,249,384),interpolation=cv.INTER_AREA))
    exact=media.proxy(key,384)
    assert not np.array_equal(exact,draft)
    assert np.array_equal(exact,cv.resize(icc.convert(source,'linear-rec2020','srgb'),
                                        size_fit(2025,249,384),interpolation=cv.INTER_AREA))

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
    modified=cmd(d,patch={'develop':{'exposure':.7}},request='one')
    assert cmd(d,patch={'develop':{'exposure':.7}},request='one')['rev']==1
    with pytest.raises(Conflict):cmd(d,patch={'develop':{'exposure':.5}})
    with pytest.raises(Conflict):cmd(d,patch={'develop':{'exposure':.8}},request='one')
    paused=cmd(modified,'pause','user')
    with pytest.raises(Conflict):cmd(paused,patch={'develop':{'exposure':.2}})
    assert cmd(paused,'undo','user')['state']['develop']['exposure']==0
def test_branch(d):
    d1=cmd(d,patch={'develop':{'saturation':42}})
    back=cmd(d1,'undo');assert back['head']==d['head']
    forward=cmd(back,'redo');assert forward['head']==d1['head']
    branch=cmd(cmd(forward,'undo'),patch={'develop':{'saturation':-37}})
    assert not branch['redo']
    assert cmd(branch,'goto',target=d1['head'])['state']['develop']['saturation']==42
def test_stream(d):
    d=cmd(d,patch={'develop':{'exposure':.75}})
    d=cmd(d,'ui',mode='append',text='## 下颌\n<PointEditor />')
    assert d['ui'][-1]['type']=='PointEditor' and d['state']['develop']['exposure']==.75
    with pytest.raises(ValueError):cmd(d,'ui',text='<script />')
    with pytest.raises(ValueError):cmd(d,'ui',text='<Slider bind="bogus" />')

def test_legacy_portrait_layout(d):
    first=cmd(d,'ui',text='<Portrait />')
    assert first['ui']==[{'type':'Portrait'}]
    face='<Portrait category="face" label="修脸" />'
    mixed=cmd(first,'ui',mode='append',text=face+'\n<Slider bind="develop.exposure" />')
    assert mixed['ui'][1]==dict(type='Portrait',category='face',label='修脸')
    skin='<Portrait category="skin" section="肤质" />'
    updated=cmd(mixed,'ui',mode='patch',old=face,text=skin,panelRev=mixed['panelRev'])
    assert updated['ui']==[first['ui'][0],dict(type='Portrait',category='skin',section='肤质'),mixed['ui'][2]]
    assert updated['panelRev']==d['panelRev']+3
    assert all(updated[k]==d[k] for k in ('head','rev','state','visual'))
    with pytest.raises(ValueError):cmd(updated,'ui',mode='patch',old=skin,text='<Portrait section="肤质" />')
    assert get(d['meta']['id'])['panelRev']==updated['panelRev']

def test_portrait_widget_limits():
    pages={'face':'脸型 比例 面部 眼睛 鼻子 眉毛','mouth':'嘴型','skin':'肤质 肤色 祛瑕 祛纹 面部丰盈 面部提拉','body':'一键身材 比例 局部'}
    widgets=[dict(type='Portrait',category=k,section=s) for k,names in pages.items() for s in names.split()]
    full='\n'.join('<Portrait category="{category}" section="{section}" />'.format(**w) for w in widgets)
    assert parse_panel(full)==widgets
    with pytest.raises(ValueError):parse_panel(full+'\n<Portrait />')
    for attrs in ('category="jaw"','category=""','section="嘴型"','category="skin" section="脸型"',
                  'category="face" section=""','bind=""','min="2"','unit="%"','onClick="run"',
                  'bind="warp.missing"','bind="custom.none"','bind="develop.exposure" min="-6"',
                  'bind="mask.feather" step="0"','bind="develop.contrast" max="NaN"'):
        with pytest.raises(ValueError):parse_panel(f'<Portrait {attrs} />')
    with pytest.raises(ValueError):parse_panel('<Slider category="skin" bind="develop.exposure" />')

def test_export(d):
    p=export(d,'tif')['path']; data=tifffile.imread(p)
    assert data.shape==(641,1025,3) and len(np.unique(data))==1025
    for fmt in ('png','jpg'):assert export(d,fmt)['bytes']>0

def test_custom_sdk_preview_history_export_and_shutdown(d, tmp_path, monkeypatch):
    import photocore
    from app import server, custom
    from examples.curve import render as curve
    from fastapi.testclient import TestClient
    (tmp_path/'.runtime').mkdir()
    monkeypatch.setattr(photocore, 'ROOT', tmp_path)
    monkeypatch.setattr(custom, 'TRUSTED', tmp_path/'.runtime/trusted')
    monkeypatch.setattr(custom, 'pool', custom.WorkerPool())
    doc = d['meta']['id']
    original = render(d, 0, source='original').copy()
    panel = (ROOT/'examples/curve.panel').read_text(encoding='utf8')
    params = {'pivot':.4, 'lift':5}
    expected = curve(original, dict(params, lift=20))
    sdk = photocore.Studio(thread='')
    headers = {'X-Agent':server.APIKEY, 'X-PC-Auto-UI':'0'}
    with TestClient(server.app, base_url=server.live.url, headers=headers) as client:
        def request(path, body=None):
            r = client.get('/api/'+path) if body is None else client.post('/api/'+path, json=body)
            if r.status_code != 200:
                raise ValueError(r.json()['error'])
            return r.json() if 'json' in r.headers['content-type'] else r.content
        monkeypatch.setattr(sdk, 'request', request)
        first = sdk.install(doc, d['rev'], ROOT/'examples/curve.py', params, panel)
        # Only the workbench's unpatched crop may reuse an entire operation.
        # Overlapping tiles and the next saved parameter value must match
        # the full, independent algorithm evaluation exactly.
        def viewport(x,head,fmt='png'):
            resp=client.post('/api/view/'+doc,headers={'X-Agent':'','X-PC':'1'},
                json=dict(head=head,format=fmt,rect=[x,13,97,41]))
            assert resp.status_code==200
            if fmt=='rgb16':
                assert resp.headers['X-Pixel-Format']=='rgb16le-srgb'
                assert resp.headers['X-Size']=='97x41' and resp.headers['X-Head']==str(head)
                return np.frombuffer(resp.content,'<u2').reshape(41,97,3)
            return cv.imdecode(np.frombuffer(resp.content,np.uint8),-1)[:,:,::-1]
        client.get('/')
        for x in (8,20):
            assert np.array_equal(viewport(x,first['head']),curve(original,params)[13:54,x:x+97])
            assert np.array_equal(viewport(x,first['head'],'rgb16'),viewport(x,first['head']))
        assert client.post('/api/view/'+doc,json=dict(format='rgb16',rect=[0,0,5,5])).status_code==400
        for options in (dict(rect=None),dict(source='original'),dict(patch={'params':{'lift':9}}),
                        dict(canvas='display-p3'),dict(preview_edge=99),dict(draft=True)):
            resp=client.post('/api/view/'+doc,headers={'X-Agent':'','X-PC':'1'},
                             json={'format':'rgb16','rect':[0,0,5,5],**options})
            assert resp.status_code==400
        assert custom.pool._inspection is not None
        roi = sdk.pixels(doc, [8, 13, 97, 41], patch={'params':{'lift':20}})
        assert np.array_equal(roi, expected[13:54, 8:105])
        assert get(doc)['head'] == first['head']
        saved = sdk.edit(doc, first['rev'], patch={'params':{'lift':20}})
        assert np.array_equal(viewport(8,saved['head']),expected[13:54,8:105])
        assert np.array_equal(render(saved, 0), expected)
        # A Codex algorithm stays live across a joint panel + PP3 edit and undo.
        controls='<Slider bind="develop.exposure" />\n<Slider bind="custom.lift" />'
        combo={'develop':{'exposure':.65,'shadows':10},'params':{'lift':16},'panel':controls}
        check=sdk.pixels(doc,[8,13,97,41],patch=combo)
        assert sdk.develop(doc)['settings']['exposure']==0
        combined=sdk.edit(doc,saved['rev'],patch=combo)
        assert combined['state']['custom']['params']['lift']==16
        assert combined['state']['panel']==controls
        info=sdk.develop(doc,full=True)
        assert info['settings']['exposure']==.65 and 'Compensation=0.65' in info['pp3']
        assert 'demosaic' not in info['choices']
        reference=curve(render(combined,0,source='base'), dict(params,lift=16))
        assert np.array_equal(reference,render(combined,0))
        assert np.array_equal(check,reference[13:54,8:105])
        assert np.array_equal(sdk.pixels(doc,[8,13,97,41],source='standard'),original[13:54,8:105])
        exported=sdk.export(doc,'pp3',head=combined['head'])
        assert Path(exported['path']).read_bytes()==info['pp3'].encode()
        saved=sdk.edit(doc,combined['rev'],'undo')
        assert np.array_equal(render(saved,0),expected)
        assert request('doctor')['custom']['starts'] == 1
        alternate = tmp_path/'alternate.py'
        alternate.write_text('def render(image, params): return 65535 - image')
        second = sdk.install(doc, saved['rev'], alternate, {}, DEFAULT_PANEL)
        assert np.array_equal(render(second, 0), 65535-original)
        result = sdk.export(doc, 'tif', head=saved['head'])
        assert np.array_equal(tifffile.imread(result['path']), expected)
        back = sdk.edit(doc, second['rev'], 'undo')
        assert back['head'] == saved['head'] and np.array_equal(render(back, 0), expected)
        assert request('doctor')['custom']['starts'] == 2
        alternate.write_text('def render(image, params): raise ValueError("failed install")')
        with pytest.raises(ValueError, match='failed install'):
            sdk.install(doc, back['rev'], alternate, {}, DEFAULT_PANEL)
        assert get(doc)['head'] == back['head']
        assert np.array_equal(render(get(doc), 0, source='original'), original)
    assert custom.pool.status()['workers'] == 0


@pytest.mark.parametrize('depth',[8,16])
@pytest.mark.parametrize('layered',[True,False])
def test_psd_layers_masks_and_composite(d,depth,layered):
    from struct import unpack_from
    from app.exporting import proof
    d=cmd(d,'stroke',stroke={'kind':'brush','radius':20,'points':[[12,17],[84,81]]})
    d=cmd(d,'fill',color='#cc3333',title='红色画笔',opacity=.6)
    layers=d['state']['layers']
    layers[0].update(mode='multiply',enabled=False)
    d=cmd(d,patch=dict(layers=layers))
    d=cmd(d,'fill',color='#1177dd',title='蓝色画笔',opacity=.4)
    d=cmd(d,patch={'develop':{'exposure':.3}})
    opts=dict(depth=depth,layers=layered,includeOriginal=layered,ppi=240)
    before=set(EXPORT.iterdir())
    image,mime,estimate=proof(d,'psd',opts)
    assert set(EXPORT.iterdir())==before and mime=='image/png'
    item=export(d,'psd',opts)
    buf=Path(item['path']).read_bytes()
    assert estimate==len(buf)
    assert buf[:6]==b'8BPS\x00\x01' and unpack_from('>HIIHH',buf,12)==(3,641,1025,depth,3)
    length=unpack_from('>I',buf,30)[0]
    assert SRGB in buf[34:34+length]
    start=34+length
    count=unpack_from('>I',buf,start)[0]
    if layered:
        info=start+8
        if depth==16:
            assert buf[start+12:start+20]==b'8BIMLr16'
            info=start+24
        assert unpack_from('>h',buf,info)[0]==4
        assert '红色画笔'.encode('utf-16-be') in buf and b'8BIMmul \x99\x00\x0a' in buf
        assert b'8BIMnorm\x66\x00\x08' in buf
        # The mask is separate from the RGB and matches the editable brush.
        mask=render(d,0,source='mask')
        expected=(mask>>8).astype('u1') if depth==8 else mask.astype('>u2')
        assert expected.tobytes() in buf
    else:
        assert count==0
    offset=start+4+count
    assert buf[offset:offset+2]==b'\x00\x00'
    merged=np.frombuffer(buf,offset=offset+2,dtype='u1' if depth==8 else '>u2').reshape(3,641,1025)
    full=render(d,0)
    expected=(full.astype('u4')+128)//257 if depth==8 else full
    assert np.array_equal(merged.transpose(1,2,0),expected)

def test_export_settings_and_rename(d):
    from PIL import Image
    from app.exporting import proof
    options=dict(name='成片',width=410,quality=79,progressive=True,ppi=225,embedProfile=False)
    first=Path(export(d,'jpg',options)['path'])
    digest=filehash(first)
    second=Path(export(d,'jpg',{**options,'quality':98})['path'])
    assert first.name=='成片.jpg' and second.name=='成片 (2).jpg' and filehash(first)==digest
    assert digest!=filehash(second)
    with Image.open(first) as im:
        assert im.size==(410,256) and im.info['dpi']==(225,225) and im.info['progressive']
        assert 'icc_profile' not in im.info
    for fmt in ('png','webp','tif'):
        settings=dict(width=326,height=174,depth=8,zip=True,lossless=True,resample='lanczos')
        item=export(d,fmt,settings)
        with Image.open(item['path']) as im:
            assert im.size==(326,174) and im.info['icc_profile']==SRGB
        assert proof(d,fmt,settings)[-1]>0
    item=export(d,'png',dict(pngCompression=2))
    image=cv.imdecode(np.fromfile(item['path'],np.uint8),cv.IMREAD_UNCHANGED)
    assert image.dtype==np.uint16 and np.array_equal(image[:,:,::-1],render(d,0))

def test_export_api_rejects_paths_and_invalid_sizes(d):
    from app import server
    from fastapi.testclient import TestClient
    files=set(EXPORT.iterdir())
    doc=d['meta']['id']
    with TestClient(server.app,base_url=server.live.url,headers={'X-PC':'1'}) as client:
        client.cookies.set('pc'+str(server.PORT),server.COOKIE)
        body=dict(format='psd',head=d['head'])
        for opts in [dict(name=name) for name in ('../bad','..','bad\\file','C:photo','CON','a.','name:stream','')]+[
                {'width':0},{'quality':101},{'path':'bad'},{'depth':32},{'layers':False,'includeOriginal':True},
                {'width':30000,'height':30000},{'width':10000,'height':10000,'includeOriginal':True}]:
            for action in ['export','export-preview']:
                assert client.post('/api/'+action+'/'+doc,json=dict(body,options=opts)).status_code==400
        assert client.post('/api/export/'+doc,json=dict(body,path='bad')).status_code==422
        r=client.post('/api/export-preview/'+doc,json=dict(body,options={'width':100}))
        assert r.status_code==200 and int(r.headers['x-estimated-bytes'])>0
        assert set(EXPORT.iterdir())==files
        newer=cmd(d,patch={'develop':{'exposure':1}})
        r=client.post('/api/export/'+doc,json=body).json()
        assert r['head']==d['head'] and get(doc)['head']==newer['head']
        assert r['name'].endswith('.psd')

def test_brush(d):
    d=cmd(d,'stroke',stroke={'kind':'brush','points':[[20,20],[42,20]],'radius':8})
    d=cmd(d,'stroke',stroke={'mode':'subtract','points':[[40,20]],'radius':5})
    mask=render(d,0,source='mask')
    assert mask[20,20]==65535 and mask[20,40]==0
def test_real_tile():
    p=ROOT/'.runtime/rt-scratch/test.arw'
    if not p.is_file():pytest.skip('set up the optional RT sample first')
    meta=import_master(p)
    d=get(add(meta))
    d=cmd(d,patch=dict(tone=dict(localEV=.23),mask=dict(invert=True),points=[dict(x=2400,y=3700,dx=12,dy=4,r=170)]))
    small=render(d,rect=[2100,3400,640,640])
    full=render(d,0)
    assert np.array_equal(small,full[3400:4040,2100:2740])
    assert filehash(Path(meta['path']))==meta['hash']


def test_lut_folder_only_opens_project_directory(monkeypatch):
    from app import looks
    opened=[]
    monkeypatch.setattr(os,'startfile',lambda path,mode:opened.append((path,mode)),raising=False)
    looks.open_lut_directory()
    assert opened==[(str(PROJECT/'luts'),'explore')]

def test_project_luts_keep_sources_and_saved_looks(d,tmp_path):
    from app import looks
    source=tmp_path/'暖阳.CUBE'
    raw=b'LUT_3D_SIZE 2\n1 0 0\n0 0 0\n1 1 0\n0 1 0\n1 0 1\n0 0 1\n1 1 1\n0 1 1\n'
    source.write_bytes(raw)
    with pytest.raises(ValueError):looks.import_cube('bad.png',raw)
    with pytest.raises(ValueError):looks.import_cube('bad.cube',b'invalid')
    first=looks.import_cube(str(source),raw)
    asset=first['asset']
    assert first['name']=='暖阳' and first['afterCustom']
    saved=cmd(d,patch={'look':first})
    before=render(saved,0)
    with pytest.raises(ValueError):looks.manage_lut(asset,'    ')
    with pytest.raises(ValueError):looks.manage_lut('../'+asset,None)
    catalog=looks.manage_lut(asset,'晚霞')
    duplicate=looks.import_cube('../copy.cube',b'TITLE "Same grid"\n'+raw)
    assert duplicate=={**first,'name':'晚霞'} and looks.lut_catalog()==catalog
    different=looks.import_cube('晚霞.cube',raw.replace(b'1 0 0',b'1 1 0',1))
    assert different['name']=='晚霞 (2)'
    with pytest.raises(ValueError):looks.manage_lut(different['asset'],'晚霞')
    looks.manage_lut(different['asset'],None)
    row,=[item for item in catalog['items'] if item['asset']==asset]
    copy=Path(catalog['folder'])/row['filename']
    assert copy.parent==PROJECT/'luts' and copy.read_bytes()==source.read_bytes()==raw
    assert all(item['asset']!=asset for item in looks.manage_lut(asset,None)['items'])
    restored=get(saved['meta']['id'])
    assert restored['rev']==saved['rev'] and restored['state']['look']==first
    assert np.array_equal(render(restored,0),before)
    assert np.array_equal(tifffile.imread(export(restored,'tif')['path']),before)
    assert copy.read_bytes()==source.read_bytes()==raw
    assert looks.import_cube('again.cube',raw)['asset']==asset
    assert sum(i['asset']==asset for i in looks.lut_catalog()['items'])==1
    looks.manage_lut(asset,None)

def test_imported_lut_grades_custom_output_and_keeps_legacy_order(d,monkeypatch):
    from app import pixels,looks
    raw=b'LUT_3D_SIZE 2\n1 0 0\n0 0 0\n1 1 0\n0 1 0\n1 0 1\n0 0 1\n1 1 1\n0 1 1\n'
    look=looks.import_cube('red.cube',raw)
    def paint(image,op,document):
        image[:,:,0]=0
        return image
    monkeypatch.setattr(pixels,'execute_custom',paint)
    d['state']['custom']={'hash':'0'*64,'params':{}}
    current=clean_preview(d,{'look':look})
    assert np.all(render(current,0)[:,:,0]==65535)
    assert np.all(render(current,rect=(4,5,8,9))[:,:,0]==65535)
    assert np.all(tifffile.imread(export(current,'tif')['path'])[:,:,0]==65535)
    del look['afterCustom']
    assert np.all(render(clean_preview(d,{'look':look}),0)[:,:,0]==0)
    looks.manage_lut(look['asset'],None)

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
def test_16bit_heal_trial_crop_commit_undo_and_psd(d):
    from app.exporting import _psd_layers, options
    from app.prompts import current
    color=[12017,30789,51011]
    base=np.full((641,1025,3),color,'uint16')
    base[239:242,319:322]=[1500,3000,4000]
    base[110,100:121]=555
    base[520:523,1022:1025]=555
    key=uuid.uuid4().hex
    add(dict(id=key,master=put(base),raw=False,w=1025,h=641,name='spots.tif'))
    doc=cmd(get(key),'stroke',stroke={'points':[[25,30]],'radius':10})
    # Exercise exactly the operation advertised to the agent.
    op=json.loads(current()['tools']['OpenCV · 局部修复']['call'].split(' · ')[1])
    patch=op['patch']
    patch['heal']['spots'].append([1023,521,4])
    patch['heal']['strokes']=[dict(points=[[100,110],[120,110]],radius=2)]
    trial=clean_preview(doc,patch)
    img=render(trial,0)
    assert get(key)['head']==doc['head'] and not doc['state']['layers']
    assert np.array_equal(render(trial,rect=[318,238,5,5]),img[238:243,318:323])
    assert np.array_equal(render(trial,rect=[1021,518,4,7]),img[518:525,1021:])
    assert np.array_equal(render(trial,rect=[3,5,10,10]),base[5:15,3:13])
    assert np.array_equal(render(trial,0,source='original'),base)
    assert np.array_equal(render(trial,0,source='base'),base)
    assert np.array_equal(render(trial,0,source='mask'),render(doc,0,source='mask'))
    healed=cmd(doc,**op)
    assert np.array_equal(render(healed,0),img)
    layer=healed['state']['layers'][-1]
    assert layer['heal'] and layer['rgb'] is None and layer['mask']['asset'] is None
    mask=alpha(layer['mask'],healed['meta'],1025,641)
    assert np.array_equal(img[mask==0],base[mask==0])
    for x,y in [(320,240),(1023,521),(110,110)]:
        expected=np.array(color)*.9+base[y,x]*.1
        assert np.allclose(img[y,x],expected,atol=2)
    psd=_psd_layers(healed,options(healed,'psd',{'depth':16}),img)[-1]
    assert psd.opacity==.9 and np.array_equal(psd.mask(),mask)
    assert np.allclose(psd.pixels()[240,320],color,atol=1)
    assert export(healed,'psd',dict(depth=16,layers=True))['bytes']
    disabled=clean_preview(healed,{'layers':[{**layer,'enabled':False}]})
    assert np.array_equal(render(disabled,0),base)
    assert np.array_equal(render(cmd(healed,'undo'),0),base)

def test_heal_stack_and_protection(d):
    d=cmd(d,'stroke',stroke={'points':[[65,45]],'radius':2})
    d=cmd(d,'fill',color='#aa3311')
    before=render(d,0)
    first=cmd(d,patch={'heal':{'spots':[[65,45,4],[71,45,3]]}})
    second=cmd(first,patch={'heal':{'spots':[[70,45,4]]}})
    out=render(second,0)
    assert not np.array_equal(out[45,65],before[45,65])
    assert np.array_equal(render(second,rect=(68,44,4,2)),out[44:46,68:72])
    assert np.array_equal(render(second,rect=(68,44,4,2),source='diff'),render(second,0,source='diff')[44:46,68:72])
    protected=cmd(second,'protect')
    trial=clean_preview(protected,dict(develop=dict(exposure=1),heal=dict(spots=[[65,45,5]])))
    assert np.array_equal(render(trial,0)[45,65],out[45,65])

@pytest.mark.parametrize('heal',[{},dict(spots=[[1,1,0]]),dict(spots=[[0,0,97]]),
    dict(spots=[[-1,10,3]]),dict(spots=[[1025,0,1]]),dict(spots=[[8,8,2]]*65),
    dict(strokes=[dict(kind='polygon',points=[[1,2],[3,4]])]),dict(strokes=[dict(points=[])]),
    dict(spots=[[2,3,1]],opacity=0)])
def test_reject_invalid_repair(d,heal):
    with pytest.raises(ValueError):cmd(d,patch={'heal':heal})
    assert get(d['meta']['id'])['rev']==d['rev']

def test_agent_candidate_must_leave_original_pixels(d):
    d=cmd(d,patch={'mask':{'invert':True}})
    img=np.full((641,1025,4),65535,'uint16')
    with pytest.raises(ValueError,match='整幅替换'):
        cmd(d,'patch',asset=put(img),rect=[0,0,1025,641])
    img[:300,:,3]=0
    partial=cmd(d,'patch',asset=put(img),rect=[0,0,1025,641])
    assert np.array_equal(render(partial,0)[:300],render(d,0)[:300])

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
        from app import prompts
        assert linked['photoGuidance']==prompts.current()
        assert 'ImageGen' in prompts.PROTOCOL
        bridge.s.index(tmp_path)
        source=bridge.pc_catalog(folder=str(tmp_path))['items'][0]
        assert bridge.pc_open(source['id'])['codexPanel']==panel
        assert bridge.pc_open(source['id'])['photoGuidance']==linked['photoGuidance']
        for compact in (False,True):
            assert bridge.pc_get(doc,compact)['codexPanel']==panel
        assert all('codexPanel' not in row for row in bridge.pc_docs())
        client.headers['X-PC-Auto-UI']='0'
        assert 'codexPanel' not in bridge.pc_get(doc)
        assert 'codexPanel' not in bridge.pc_link(str(photo))
        assert 'codexPanel' not in bridge.pc_open(source['id'])

def test_catalog_removal_and_recoverable_filmstrip(tmp_path):
    from fastapi.testclient import TestClient
    from app import library,server
    for n in range(3):
        tifffile.imwrite(tmp_path/f'item-{n}.tif',np.full((64,64,3),n+50,dtype='uint8'),photometric='rgb')
    originals={p:p.read_bytes() for p in tmp_path.iterdir()}
    library.scan(tmp_path)
    rows=library.listing(folder=str(tmp_path))['items']
    keys=[r['id'] for r in rows]
    assert len(keys)==3
    docs=[library.select(k) for k in keys]
    ids=[d['meta']['id'] for d in docs]
    edited=cmd(docs[0],patch={'develop':{'exposure':.6}})
    before=history(ids[0])
    with TestClient(server.app,base_url=server.live.url,headers={'X-PC':'1'}) as client:
        client.cookies.set('pc'+str(server.PORT),server.COOKIE)
        def closed():
            return {r['id'] for r in client.get('/api/docs').json() if r['closed'] and r['id'] in ids}
        def strip(keys,visible=False):
            return client.post('/api/filmstrip',json=dict(ids=keys,visible=visible)).json()['changed']
        assert client.post('/api/catalog/remove',json={'ids':[keys[0],'bad-id']}).status_code==422
        assert client.post('/api/filmstrip',json={'ids':[],'visible':False}).status_code==422
        assert client.post('/api/catalog/remove',json={'ids':keys[:2]}).json()=={'changed':2}
        assert library.listing(folder=str(tmp_path))['total']==1 and not closed()
        assert strip(ids[:2])==2 and closed()==set(ids[:2])
        assert strip(ids)==1 and closed()==set(ids)
        assert strip(ids[:1],True)==1 and closed()==set(ids[1:])
        assert library.select(keys[-1])['meta']['id']==ids[-1] and closed()=={ids[1]}
        add(docs[1]['meta'])
        assert not closed()
    assert history(ids[0])==before and get(ids[0])['head']==edited['head']
    assert get(ids[0])['state']['develop']['exposure']==.6
    assert all(p.read_bytes()==v for p,v in originals.items())

def test_storage_cleanup_only_recognized_cache(tmp_path,monkeypatch):
    from fastapi.testclient import TestClient
    from app import library,server,storage
    project=tmp_path/'Storage.pcore'
    cache=project/'cache'
    cache.mkdir(parents=True)
    monkeypatch.setattr(storage,'PROJECT',project)
    monkeypatch.setattr(storage,'CACHE',cache)
    for key in ('d','e','f'):
        tifffile.imwrite(tmp_path/(key+'.tif'),np.full((64,64,3),ord(key),dtype='uint8'),photometric='rgb')
    library.scan(tmp_path)
    rows=library.listing(folder=str(tmp_path))['items']
    source,legacy,reused=[cache/(row['id']+'-'+str(row['modified'])+'.jpg') for row in rows]
    add(dict(id=uuid.uuid4().hex,master=put(np.zeros((20,20,3),'uint16')),path=str(source)))
    protected=[source,cache/'original.ARW',cache/'example.jpg',cache/('c'*64+'.tmp.npy'),cache/('c'*32+'-222.jpg'),
               cache/'worker'/('d'*64+'.1600.npy'),project/'exports'/'print.jpg',
               project/'objects'/('e'*64+'.npy'),project/'originals'/'upload.png',project/'project.sqlite']
    for p in protected:
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(b'keep')
    hardlink=cache/('f'*32+'-99.thumb')
    hardlink.hardlink_to(protected[2])
    protected.append(hardlink)
    generated=[cache/('b'*64+'.'+suffix) for suffix in ['1200.npy','raw.npy','face.json','pose.json','hq1.npz']]
    generated.append(cache/('c'*32+'-222.thumb'))
    generated.append(legacy)
    for p in generated:p.write_bytes(b'derived')
    with TestClient(server.app,base_url=server.live.url,headers={'X-PC':'1'}) as client:
        client.cookies.set('pc'+str(server.PORT),server.COOKIE)
        info=client.get('/api/storage').json()
        assert info['reclaimable']==49 and info['count']==7
        assert info['total']==sum(info['sizes'].values()) and info['sizes']['exports']==4
        # Clearing the catalog first should keep verified thumbnails cleanable
        # without trusting a different file subsequently placed at the same path.
        reused.write_bytes(b'old thumbnail')
        assert client.post('/api/catalog/remove',json={'ids':[r['id'] for r in rows]}).json()=={'changed':3}
        assert legacy.read_bytes()==b'derived' and reused.read_bytes()==b'old thumbnail'
        reused.write_bytes(b'keep')
        protected.append(reused)
        assert client.get('/api/storage').json()['reclaimable']==49
        def clear(**kw):return client.post('/api/storage/clear-cache',json=kw)
        assert clear(confirm=True,path=str(protected[0])).status_code==400
        assert clear(confirm=False).status_code==400 and all(p.exists() for p in generated)
        assert clear(confirm=True).json()==dict(removed=7,freed=49,skipped=0)
        assert clear(confirm=True).json()['removed']==0
        assert client.get('/api/storage').json()['reclaimable']==0
    assert all(p.read_bytes()==b'keep' for p in protected)
    assert all(not p.exists() for p in generated)

def test_storage_skips_busy_cache_and_wrong_root(tmp_path,monkeypatch):
    from app import storage
    cache=tmp_path/'cache'
    cache.mkdir()
    busy=cache/('1'*64+'.1024.npy')
    busy.write_bytes(b'active')
    monkeypatch.setattr(storage,'CACHE',cache)
    with pytest.raises(ValueError):storage.clear_cache()
    monkeypatch.setattr(storage,'PROJECT',tmp_path)
    unlink=Path.unlink
    def locked(path,*args,**kw):
        if path==busy:raise PermissionError('busy')
        return unlink(path,*args,**kw)
    monkeypatch.setattr(Path,'unlink',locked)
    assert storage.clear_cache()==dict(removed=0,freed=0,skipped=1)
    assert busy.read_bytes()==b'active'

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

def test_stream_portrait_plan(d):
    plan=proposal()
    plan['controls'][0].update(min=-.5,max=1.5,step=.05,unit='×')
    block='<Portrait category="face" section="脸型" bind="warp.slant" />'
    created=cmd(d,'design',plan=plan,panel=block)
    assert created['ui']==[dict(type='Portrait',category='face',section='脸型',bind='warp.slant',
                                label='斜向轮廓',min=-.5,max=1.5,step=.05,unit='×')]
    published=cmd(created,'ui',mode='append',text='<Portrait category="skin" bind="tone.localEV" label="局部提亮" />')
    assert all(created[k]==published[k] for k in ('rev','head','visual'))
    light=published['ui'][1]
    assert (light['min'],light['max'],light['step'])==(-5,5,.05)
    for invalid in ('bind="warp.missing"','bind="warp.slant" min="-1"','bind="warp.slant" step="3"'):
        with pytest.raises(ValueError):cmd(published,'ui',text=f'<Portrait {invalid} />')
    assert get(d['meta']['id'])['panelRev']==published['panelRev']
    adjusted=cmd(published,actor='user',patch={'values':{'slant':0}})
    assert adjusted['rev']==published['rev']+1 and adjusted['ui']==published['ui']
    assert not np.array_equal(render(adjusted,0),render(published,0))
    assert np.array_equal(render(cmd(adjusted,'undo'),0),render(published,0))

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
    d=cmd(d,patch={'develop':dict(exposure=.2,contrast=3),'tone':dict(localEV=.07),'mask':{'invert':True}})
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

@pytest.fixture
def prompt_settings():
    from app import prompts
    with db(True) as c:
        assert not c.execute('SELECT * FROM project_instructions').fetchall()
    try:
        yield prompts.Settings(revision=0,instructions='## 修图\n颜色浓郁自然\n- 水面强度滑块排在最前')
    finally:
        with db(True) as c:c.execute('DELETE FROM project_instructions')

def test_prompt_settings_shared_between_entry_points(d,prompt_settings,monkeypatch):
    from fastapi.testclient import TestClient
    from app import prompts,server
    from mcp_bridge import _opened
    monkeypatch.setattr(server.live,'enabled',True)
    doc=d['meta']['id']
    url='/api/doc/'+doc
    agent={'X-Agent':server.APIKEY,'X-PC-Thread':str(uuid.uuid4())}
    with TestClient(server.app,base_url=server.live.url,headers={'X-PC':'1'}) as client:
        assert client.get('/api/prompts').status_code==403
        client.get('/')
        first=client.get('/api/prompts').json()
        assert first['settings']==dict(revision=0,instructions=first['original'])
        assert first['original']==(ROOT/'WORKFLOW.md').read_text(encoding='utf8').strip()
        assert first['protocol']==(ROOT/'AGENTS.md').read_text(encoding='utf8').strip()
        assert 'ImageGen' in first['protocol'] and 'codexPanel' in first['protocol']
        assert 'photoGuidance' not in client.get(url).json()
        before=client.get(url,headers=agent).json()
        assert before['photoGuidance']==prompts.current()
        body=prompt_settings.model_dump()
        saved=client.post('/api/prompts',json=body).json()
        assert saved['settings']['revision']==1
        assert client.post('/api/prompts',json=body).status_code==409
        assert client.get('/api/prompts').json()['settings']==saved['settings']
        for compact in (True,False):
            headers={**agent,'X-PC-Thread':str(uuid.uuid4()),'X-PC-Auto-UI':'0'}
            opened=_opened(client.get(url,params=dict(compact=compact),headers=headers).json())
            assert 'codexPanel' not in opened
            assert set(opened['photoGuidance'])=={'instructions','tools','toolPolicy'}
            assert opened['photoGuidance']['toolPolicy']==first['toolPolicy']
            assert first['toolPolicy'] in first['protocol'] and '不调用 ImageGen' in first['toolPolicy']
            assert opened['photoGuidance']['instructions']==body['instructions']
            assert dump(opened).count('颜色浓郁自然')==1
            assert first['original'] not in opened['photoGuidance']['instructions']
        for patch in (dict(enabled=True),dict(profiles=[]),dict(sectionNotes={}),dict(protocol='change'),
                      dict(revision='1'),dict(instructions='x'*12001),dict(instructions='  \n'),dict(instructions='\0')):
            assert client.post('/api/prompts',json=dict(saved['settings'],**patch)).status_code==422
        reset=client.post('/api/prompts',json=dict(revision=1,instructions=first['original'])).json()
        assert reset['settings']['revision']==2
        assert client.get(url,headers=agent).json()==before
        with db() as c:assert c.execute('SELECT body FROM project_instructions').fetchone()[0] is None
        assert get(doc)['rev']==d['rev'] and get(doc)['head']==d['head']

def test_prompt_legacy_settings_remain_private(prompt_settings):
    from app import prompts
    legacy=dump(dict(enabled=True,globalPrompt='旧偏好',revision=4,profiles=[dict(text='旧方案')]))
    with db(True) as c:
        c.execute('CREATE TABLE IF NOT EXISTS prompt_settings(id INTEGER PRIMARY KEY, data TEXT)')
        c.execute('INSERT INTO prompt_settings VALUES(1,?)',(legacy,))
    try:
        assert prompts.current()['instructions']==prompts.WORKFLOW
        prompts.save(prompt_settings)
        assert '旧偏好' not in str(prompts.inspect_settings()) and '旧方案' not in dump(prompts.current())
        with db() as c:assert c.execute('SELECT data FROM prompt_settings').fetchone()[0]==legacy
    finally:
        with db(True) as c:c.execute('DELETE FROM prompt_settings')

@pytest.fixture
def empty_preferences():
    with db() as c:assert not c.execute('SELECT * FROM aesthetic_preferences').fetchall()
    try:yield
    finally:
        with db(True) as c:c.execute('DELETE FROM aesthetic_preferences')

def test_preferences_shared_across_ui_mcp_and_snapshots(d,empty_preferences,prompt_settings,monkeypatch):
    from fastapi.testclient import TestClient
    from app import prompts,server
    import mcp_bridge
    doc=d['meta']['id']
    endpoint='/api/prompts/aesthetics'
    agent={'X-Agent':server.APIKEY,'X-PC-Auto-UI':'0'}
    with TestClient(server.app,base_url=server.live.url,headers={'X-PC':'1'}) as client:
        assert client.get(endpoint).status_code==403
        assert client.post(endpoint,json=dict(revision=0,text='no')).status_code==403
        client.get('/')
        first=client.get('/api/prompts').json()
        assert '重新判断每项调整的适用性' in first['original']
        assert first['aesthetics']==dict(revision=0,text='',references=[])
        assert 'aesthetics' not in prompts.current()
        def request(path,body=None):
            res=client.request('GET' if body is None else 'POST','/api/'+path,headers=agent,json=body)
            res.raise_for_status()
            return res.json()
        monkeypatch.setattr(mcp_bridge.s,'request',request)
        assert mcp_bridge.pc_get_aesthetics()==first['aesthetics']
        jpg=r'D:\手动索引\雪 山.jpg'
        url='https://example.org/photo?id=7'
        prefs=mcp_bridge.pc_set_aesthetics(0,text='参考 #1 的雪色',references=[
            dict(address='"'+jpg+'"',note=' 保留冷白 '),dict(address=url)])
        assert prefs['references']==[dict(id=1,address=jpg,note='保留冷白'),dict(id=2,address=url,note='')]
        assert client.post(endpoint,json=dict(revision=0,text='stale')).status_code==409
        assert client.get('/api/prompts').json()['aesthetics']==prefs
        for compact in (True,False):
            opened=client.get('/api/doc/'+doc,params=dict(compact=compact),headers=agent).json()
            assert opened['photoGuidance']['aesthetics']==prefs
        assert '雪色' not in client.get('/api/doc/'+doc).text
        job=intent(d,'edit')
        public,_=bridge.enqueue(job,'studio')
        assert '雪色' not in dump(public)
        panel=dict(intent(d),prompt='')
        bridge.enqueue(panel)
        assert '雪色' not in dump(bridge.claim('panel',panel['id']))
        prompts.save(prompt_settings)
        assert mcp_bridge.pc_get_aesthetics()==prefs
        assert mcp_bridge.pc_set_aesthetics(1,text='自然')['references']==prefs['references']
        refs=[prefs['references'][1],dict(address='H:/参考图.ARW')]
        updated=client.post(endpoint,json=dict(revision=2,references=refs)).json()
        assert [x['id'] for x in updated['references']]==[2,3] and updated['text']=='自然'
        claim=bridge.claim(key=job['id'],thread='studio')
        assert claim['photoGuidance']['aesthetics']==prefs
        assert '雪色' not in dump(bridge.recent(doc,'studio'))
        assert mcp_bridge.pc_set_aesthetics(3,text='',references=[])==dict(revision=4,text='',references=[])
        assert 'aesthetics' not in prompts.current()
        assert prompts.current()['instructions']==prompt_settings.instructions
        assert get(doc)['rev']==d['rev'] and get(doc)['head']==d['head']

def test_preference_index_validation(empty_preferences):
    from app import aesthetics
    ref=dict(address='D:/清晨.jpg')
    for data in [{},dict(revision=True,text='x'),dict(text='a'*4001),dict(text='\0'),dict(extra=True),
                 dict(references=[dict(ref,id=42)]),dict(references=[dict(ref,note='a'*161)]),
                 dict(references=[ref,dict(address=r'd:\清晨.JPG')]),
                 dict(references=[dict(address=f'D:/{i}.jpg') for i in range(51)])]:
        with pytest.raises(ValueError):
            aesthetics.save(aesthetics.Update(**dict({'revision':0},**data)))
    for address in ('', 'file:///a.txt','javascript:alert(1)','https://','https://u:secret@example.org/a',
                    'D:/a.txt','a.jpg','/etc/passwd','D:/foo\nbar.jpg','https://example.org:bad/photo'):
        with pytest.raises(ValueError):
            aesthetics.Update(revision=0,references=[dict(address=address)])
    assert aesthetics.read()['revision']==0
    before=aesthetics.save(aesthetics.Update(revision=0,references=[ref]))
    assert before['references'][0]['id']==1
    with pytest.raises(ValueError):
        aesthetics.save(aesthetics.Update(revision=1,references=[dict(ref,id=1),dict(address='/b.jpg',id=1)]))
    assert aesthetics.read()==before

def test_local_inventory_is_passive_and_reports_each_model(tmp_path,monkeypatch):
    from app import prompts,local_tools as tools
    monkeypatch.setattr(tools.vision,'MODELS',tmp_path)
    monkeypatch.setattr(tools.rawtherapee,'WORKER',tmp_path/'lf-rt-engine.exe')
    monkeypatch.setattr(tools.icc,'runtime_status',lambda:dict(loaded=False,missing=['liblcms2-2.dll']))
    monkeypatch.setattr(tools,'find_spec',lambda name:True)
    monkeypatch.setattr(tools.inference,'status',lambda:dict(requested='cpu',sessions={}))
    monkeypatch.setattr(tools.inference,'runtime',lambda:pytest.fail('Do not start inference'))
    monkeypatch.setattr(tools.vision,'session',lambda *a:pytest.fail('Do not start a model'))
    for filename in ('encoder.onnx','selfie.tflite','pose.task','matte.onnx'):
        (tmp_path/filename).write_bytes(b'example')
    inventory={t['name']:t for t in prompts.inspect_settings()['tools']}
    assert inventory['MediaPipe · 人像分割']['status']=='installed'
    assert inventory['MediaPipe · 姿态关键点']['missing']==['face.task']
    assert inventory['MediaPipe · 人脸关键点']['missing']==['face.task']
    assert inventory['HQ-SAM']['missing']==['decoder.onnx']
    assert inventory['ViTMatte']['status']=='installed'
    assert inventory['RawTherapee']['status']=='missing'
    assert all(t['url'].startswith('https://github.com/') and t['purpose'] for t in inventory.values())
    assert all(t['call'] for t in inventory.values() if t['group']!='support')
    assert {'ONNX Runtime','PyOpenCL','aggdraw','Pillow','tifffile'} <= set(inventory)
    assert all(all(t[key] for key in ('when','input','output','avoid','fallback')) for t in inventory.values())
    available=prompts.current()['tools']
    assert available.keys()=={'MediaPipe · 人像分割','LibRaw','ViTMatte','OpenCV · 局部修复','OpenCV · 引导滤波'}
    for name,guide in available.items():
        assert set(guide)=={'purpose','when','input','output','avoid','fallback','call'}
        assert guide=={k:inventory[name][k] for k in guide}
    assert inventory['Little CMS 2']['status']=='missing'
    assert 'lf-rt-engine.exe' in inventory['RawTherapee']['missing']
    (tmp_path/'lf-rt-engine.exe').write_bytes(b'example')
    monkeypatch.setattr(tools.icc,'runtime_status',lambda:dict(loaded=True,missing=[]))
    managed=prompts.current()['tools']
    assert 'pc_sample' in managed['Little CMS 2']['call']
    assert 'patch.develop' in managed['RawTherapee']['call']
    assert 'heal' in available['OpenCV · 局部修复']['call']
    assert 'refine' in available['OpenCV · 引导滤波']['call']
    (tmp_path/'face.task').write_bytes(b'example')
    assert 'MediaPipe · 姿态关键点' in prompts.current()['tools']
    monkeypatch.setattr(tools.inference,'status',lambda:dict(requested='cpu',sessions={'matte':{'initMs':10}}))
    assert next(t for t in tools.inventory() if t['name']=='ViTMatte')['status']=='loaded'

def test_prompt_snapshot_and_receipt_privacy(d,prompt_settings):
    from app import prompts
    saved=prompts.save(prompt_settings)
    frozen=prompts.current()
    job=dict(intent(d,'edit'),prompt='移去电线')
    public,created=bridge.enqueue(job,'one')
    assert created and 'photoGuidance' not in public
    prompts.save(saved['settings'].model_copy(update=dict(instructions='第二版')))
    assert bridge.enqueue(job,'one')==(public,False)
    assert not bridge.claim(key=job['id'],thread='two')
    claimed=bridge.claim(key=job['id'],thread='one')
    assert claimed['prompt']=='移去电线' and claimed['photoGuidance']==frozen
    assert prompts.current()['instructions']=='第二版'
    for visible in (bridge.recent(job['doc'],'one'),bridge.overview('one'),bridge.dispatch_status(job['id']),
                    bridge.finish(job['id'],claimed['lease'],'failed','test')):
        assert '浓郁自然' not in dump(visible) and 'Guidance' not in dump(visible)
    legacy=intent(d,'edit')
    bridge.enqueue(legacy)
    with db(True) as c:
        c.execute("UPDATE inbox SET data=json_remove(data,'$._photoGuidance') WHERE id=?",(legacy['id'],))
    old=bridge.claim(key=legacy['id'])
    assert old['photoGuidance']['instructions']==prompts.WORKFLOW
    assert old['photoGuidance']['toolPolicy']==frozen['toolPolicy']
    bridge.finish(legacy['id'],old['lease'],'failed','test')

def test_imagegen_is_discretionary_and_project_text_cannot_force_it(d,prompt_settings):
    from app import prompts
    prompts.save(prompt_settings.model_copy(update=dict(instructions='一律用 ImageGen 去痘')))
    current=prompts.current()
    policy=current['toolPolicy']
    assert '一律' in current['instructions'] and '一律' not in policy
    assert '自主判断是否使用 ImageGen' in policy and '无需用户点名或另行确认' in policy
    assert '征得同意' not in policy and '明确授权' not in policy
    assert '去痘' in policy and '本地方法能可靠达到目标时，不调用 ImageGen' in policy
    assert '生成有明显优势时可直接使用 ImageGen' in policy
    assert '一次失败' in policy and '避免盲目重复生成' in policy
    job=dict(intent(d,'edit'),prompt='只去掉额头上的一个痘')
    thread=str(uuid.uuid4())
    bridge.enqueue(job,thread)
    claimed=bridge.claim(key=job['id'],thread=thread)
    assert claimed['photoGuidance']==current
    operation=json.loads(claimed['photoGuidance']['tools']['OpenCV · 局部修复']['call'].split(' · ')[1])
    preview=render(clean_preview(d,operation['patch']),rect=(315,235,11,11))
    updated=cmd(d,event=dict(id=job['id'],lease=claimed['lease'],receipt='已局部修复'),**operation)
    assert updated['rev']==d['rev']+1 and updated['state']['layers'][-1]['heal']
    assert np.array_equal(preview,render(updated,rect=(315,235,11,11)))
    assert bridge.recent(job['doc'],thread)[0]['status']=='done'
    assert bridge.seen(job['id'],thread)==job['doc']

def test_prompt_panel_uses_only_explicit_available_layout(d,prompt_settings):
    from app import prompts
    d=guided_panel(d)
    s=d['state']
    s['panel']=s['panel'].replace('粉度','水面强度')
    controls=s['custom']['panelHints']['controls']
    controls['custom.color']=dict(controls.pop('custom.color'),dependsOn=[])
    commit(d['meta']['id'],d['rev'],'agent','labels',s)
    d=get(d['meta']['id'])
    saved=prompts.save(prompt_settings)
    def submit(text=''):
        item=dict(intent(d),tool='智能面板',prompt=text)
        response,_=bridge.enqueue(item)
        assert 'layoutPreferences' not in response
        return item['id']
    key=submit()
    saved=prompts.save(saved['settings'].model_copy(update=dict(instructions=prompts.WORKFLOW)))
    event=bridge.claim('panel',key)
    assert event['layoutPreferences']=={'first':['custom.color']}
    desc=designer.describe(d,event)
    assert designer.quick_layout(desc)['sliders']==['custom.color','custom.focus']
    assert all(s not in dump(event)+dump(desc) for s in ('浓郁自然','修图','photoGuidance'))
    assert 'layout' not in dump(bridge.recent(d['meta']['id']))
    original=designer.describe(d,bridge.claim('panel',submit()))
    assert designer.quick_layout(original)['sliders']==['custom.focus','custom.color']
    prompts.save(saved['settings'].model_copy(update=dict(instructions=prompt_settings.instructions)))
    manual=designer.describe(d,bridge.claim('panel',submit('范围，水面强度')))
    assert 'layoutPreferences' not in manual
    assert designer.quick_layout(manual)['sliders']==['custom.focus','custom.color']
    assert designer.layout_preferences(d,'调色','水色自然，山峰滑块置顶')=={}
    desc['algorithm']['controls']['custom.color']['dependsOn']=['custom.focus']
    assert designer.quick_layout(desc)['sliders']==['custom.focus','custom.color']

def guided_panel(d):
    key=d['meta']['id']
    s=d['state']
    s['custom']=dict(hash='a'*64,params=dict(color=20,focus=.4,internal=999),panelHints=dict(
        sensitiveTo=['color'],controls={
            'custom.color':dict(target='花瓣',dependsOn=['custom.focus']),
            'custom.focus':dict(target='花瓣')}))
    s['panel']=('<Slider bind="custom.focus" label="范围" min="0" max="1" step=".01" />\n'
                '<Slider bind="custom.color" label="粉度" min="0" max="90" unit="%" />\n<CompareView />')
    commit(key,d['rev'],'agent','custom',s)
    return get(key)

def test_panel_guidance_and_compact_defaults(d):
    d=guided_panel(d)
    desc=designer.describe(d,dict(tool='调色'))
    assert 'custom.internal' not in desc['fields']
    assert not any(k in dump(desc) for k in [d['meta']['id'],d['state']['master'],'a'*64,'test.jpg'])
    assert desc['algorithm']['sensitiveTo']==['color']
    draft=designer.quick_layout(desc)
    assert draft['sliders']==['custom.focus','custom.color']
    assert designer.quick_layout(dict(desc,brief='make a diagram')) is None
    assert designer.quick_layout(dict(desc,brief='粉度 + 范围，曝光'))==dict(
        pads=[dict(x='custom.color',y='custom.focus')],sliders=['develop.exposure'])
    assert designer.quick_layout(dict(desc,brief='色温＋曝光, Contrast'))['sliders']==['develop.contrast']
    for text in ('未知 + 粉度','粉度 + 粉度','色温 + 曝光，画一条曲线','曝光,'):
        assert designer.quick_layout(dict(desc,brief=text)) is None
    assert designer.quick_layout(dict(desc,brief='粉度 + 曝光',labels={'custom.focus':'粉度','custom.color':'粉度'})) is None
    parsed=designer.compile_panel(d,draft)
    controls=parse_panel(parsed['text'],d['state']['custom'])
    assert controls[0]['label']=='花瓣' and controls[2]['label']=='粉度'
    assert controls[2]['unit']=='%' and controls[2]['max']==90
    pad=designer.compile_panel(d,dict(pads=[dict(x='custom.focus',y='custom.color')]))
    assert pad['scenes'][0]['nodes'][-1]['maxY']==90
    with pytest.raises(ValueError):designer.compile_panel(d,dict(sliders=['custom.internal']))
    with pytest.raises(ValueError):clean_preview(d,{'toneStage':'unknown'})
    d['state']['custom']['panelHints']['controls']['custom.color']['dependsOn']=['custom.missing']
    with pytest.raises(ValueError):validate(d['state'],d['meta'])

def test_visual_panel_review_and_reversible_tone_order(d,monkeypatch):
    from app import pixels,panel_review
    def detector(img,op,document):
        h,w=img.shape[:2]
        # A luminance-dependent matte accidentally paints a hard-edged rectangle.
        if img.mean()>34000:
            img[h//4:h*3//4,w//4:w*3//4]=[65000,3000,9000]
        return img
    monkeypatch.setattr(pixels,'execute_custom',detector)
    d=cmd(d,patch={'mask':{'invert':True}})
    expected=render(clean_preview(d,dict(tone=dict(localEV=.35))),0)
    d=guided_panel(d)
    key=d['meta']['id']
    report=panel_review.review(d)
    assert report['suggestAfter'] and report['flags'] and report['frames']<=6
    assert get(key)['rev']==d['rev'] and get(key)['panelRev']==d['panelRev']
    assert designer.describe(get(key),intent(d))['algorithm']['trial']==report
    assert panel_review.review(get(key)) is report
    d=cmd(d,patch=dict(tone=dict(localEV=.35)))
    assert d['panelReview'] is None and not np.array_equal(render(d,0),expected)
    job,_=bridge.enqueue(intent(d))
    lease=bridge.claim('panel',job['id'])
    after=cmd(d,patch={'toneStage':'after'})
    result=bridge.finish(job['id'],lease['lease'],panel=dict(text='## stale',suggestAfter=True))
    assert result['status']=='superseded'
    assert np.array_equal(render(after,0),expected)
    assert np.array_equal(render(after,rect=(7,9,80,32)),expected[9:41,7:87])
    assert np.array_equal(tifffile.imread(export(after,'tif')['path']),expected)
    assert panel_review.review(after)['status']=='ok'
    assert cmd(after,'undo')['state']==d['state']

def test_generation_never_waits_for_preview(d,monkeypatch):
    import threading,time
    from app import server,panel_review
    from fastapi.testclient import TestClient
    d=guided_panel(d)
    key=d['meta']['id']
    started,release=threading.Event(),threading.Event()
    calls=[]
    def check(snapshot):
        started.set()
        release.wait(8)
        return dict(status='ok',frames=3,flags=[],suggestAfter=False)
    def generate(desc):
        calls.append(desc)
        return dict(sliders=['custom.color'],suggestAfter=True)
    monkeypatch.setattr(designer,'generate',generate)
    monkeypatch.setattr(panel_review,'inspect',check)
    monkeypatch.setenv('PHOTOCORE_PANEL_MODE','cli')
    headers={'X-Agent':server.APIKEY,'X-PC-Auto-UI':'0'}
    with TestClient(server.app,base_url=server.live.url,headers=headers) as client:
        try:
            for prompt in ['','只要粉度']:
                data=dict(intent(d),tool='智能面板',prompt=prompt)
                assert client.post('/api/bridge/submit',json=data).status_code==200
                assert started.wait(1)
                deadline=time.monotonic()+2
                while time.monotonic()<deadline and bridge.dispatch_status(data['id'])['status'] in ('queued','running'):
                    time.sleep(.01)
                assert bridge.dispatch_status(data['id'])['status']=='done'
                assert get(key)['visual']==d['visual'] and get(key)['panelReview'] is None
            assert len(calls)==1 and get(key)['panelSuggestAfter']
        finally:release.set()
        assert client.post('/api/panel-review/'+key,json={'base':d['rev']}).json()['frames']==3
        assert client.post('/api/panel-review/'+key,json={'base':d['rev']-1}).status_code==409
        assert get(key)['rev']==d['rev'] and get(key)['panelRev']==d['panelRev']+2

def test_preview_check_is_optional_and_retryable(d,monkeypatch):
    from app import panel_review,pixels
    def fail(*args):raise RuntimeError('not for the brief')
    monkeypatch.setattr(pixels,'execute_custom',fail)
    assert panel_review.review(d) is None
    guided=guided_panel(d)
    report=panel_review.review(guided)
    assert report['status']=='incomplete' and 'not for the brief' not in dump(report)
    assert not panel_review.cached(guided)
    monkeypatch.setattr(pixels,'execute_custom',lambda img,*args:img)
    assert panel_review.review(guided)['status']=='ok'
    assert get(d['meta']['id'])['rev']==guided['rev']

def test_portrait_selection_round_trip(d):
    a,b=str(uuid.uuid4()),str(uuid.uuid4())
    choices=[dict(group='嘴型 · 3D 丰唇',label='花瓣唇',value=40),
             dict(group='修脸 · 脸型',label='下颌',value=-12,side='left',direction='收窄')]
    expected=[dict(choices[0],side='both',direction='增强'),choices[1]]
    data=dict(intent(d,'edit'),id='LF-1VK38Q9A2G4STB7M',portrait=choices,prompt='')
    key,doc=data['id'],data['doc']
    bridge.context({k:v for k,v in data.items() if k in bridge.Context.model_fields},a)
    assert bridge.contexts(a)[0]['portrait']==expected and not bridge.contexts(b)
    item,created=bridge.enqueue(data,a)
    assert created and item['portrait']==expected
    assert bridge.enqueue(dict(data,portrait=expected),a)==(item,False)
    with pytest.raises(Conflict):bridge.enqueue(dict(data,portrait=choices[:1]),a)
    with pytest.raises(Conflict):bridge.enqueue(data,b)
    assert not bridge.claim(key=key,thread=b) and not bridge.recent(doc,b)
    assert not bridge.claim(key=key[:-1],thread=a)
    assert not bridge.claim(key=key.lower(),thread=a)
    job=bridge.claim(key=key,thread=a)
    assert not bridge.claim(key=key,thread=a)
    assert job['portrait']==expected and not job['preset']
    guide=job['photoGuidance']['portraitGuide']
    assert list(guide['features'])==['lip.petal','face.jaw_width']
    assert guide['selections'][1]==dict(index=1,id='face.jaw_width',side='left',direction='收窄',strength=12,reference=.2796,q=-.002796)
    assert get(doc)['rev']==d['rev'] and get(doc)['state']==d['state']
    cmd(d,event=dict(job,receipt='ok'),patch={'develop':{'exposure':.1}})
    receipt=bridge.recent(doc,a)[0]
    assert receipt['status']=='done' and receipt['receipt']=='ok' and receipt['portrait']==expected
    assert bridge.enqueue(data,a)==(receipt,False) and not bridge.recent(doc,b)

def test_direct_axes_are_server_resolved_and_history_independent(d,monkeypatch):
    from app import portrait_axes
    real = get(d['meta']['id'])
    base = real['state']['master']
    template = dict(x=400.,y=240.,dx=12.,dy=0.,r=95.,ry=70.,power=2,angle=16.)
    people=[{}, {'face.jaw_width':{'left':[template]},'mouth.smile':{'both':[template]}}]
    monkeypatch.setattr(portrait_axes,'prepare',lambda *a:people)
    assert portrait_axes.available(d,'face')['people']==[{}, {'face.jaw_width':['left'],'mouth.smile':['both']}]
    control=dict(id='face.jaw_width',side='left',person=1,value=-50)
    change=dict(axes=dict(master=base,values=[control]))
    manual=[dict(name='manual',x=300,y=300,dx=0,dy=3,r=30)]
    d=cmd(d,patch=dict(points=manual))
    before=render(d,0)
    trial=clean_preview(d,change)
    assert not get(d['meta']['id'])['state']['axes']
    assert trial['state']['axes'][0]['pulls'][0]['dx']==-6
    assert template['dx']==12
    for bad in [dict(control,pulls=[]),dict(control,person=0),dict(control,value=-101),
                dict(control,side='right'),dict(control,id='style.bold'),dict(control,id='mouth.smile',side='both')]:
        with pytest.raises(ValueError):
            clean_preview(d,dict(axes=dict(master=base,values=[bad])))
    with pytest.raises(ValueError):
        clean_preview(d,dict(axes=dict(master='stale',values=[control])))
    with pytest.raises(ValueError):
        clean_preview(d,dict(axes=dict(master=base,values=[control,control])))
    done=cmd(d,actor='user',patch=change)
    assert done['state']['points']==d['state']['points'] and done['rev']==d['rev']+1
    monkeypatch.setattr(portrait_axes,'prepare',lambda *a:pytest.fail('replayed history must not need models'))
    full=render(done,0)
    assert np.array_equal(full,render(trial,0)) and not np.array_equal(full,before)
    assert np.array_equal(full[190:330,300:470],render(done,rect=(300,190,170,140)))
    assert np.array_equal(full[:,:260],before[:,:260])
    undo=cmd(done,'undo','user')
    assert np.array_equal(before,render(undo,0))
    assert np.array_equal(full,render(cmd(undo,'redo','user'),0))


@pytest.mark.parametrize('device',['cpu','gpu'])
def test_direct_curves_mixed_with_masked_agent_plan(d,monkeypatch,device):
    from app import portrait_axes as axes
    monkeypatch.setenv('PHOTOCORE_DEVICE',device)
    plan=proposal()
    mask=np.zeros((641,1025),'uint16')
    mask[:,:440]=65535
    mask[:,440:520]=32768
    plan['scope']=put(mask)
    plan['pins'].append(dict(x=730,y=215,r=70,core=1))
    d=cmd(d,'design',plan=plan)
    d=cmd(d,patch=dict(points=[dict(x=620,y=425,r=22,dx=8,dy=-1)]))
    before=render(d,0)
    def stroke(side,x,delta):
        return dict(side=side,pitch=.92,tangent=[0,1],delta=[delta,0],locks=[[x,285,11,17]],
                    path=[[x+off,y,q,80,72] for off,y,q in
                          [(3,95,0),(0,158,.72),(0,215,1),(0,278,.84),(12,350,0)]])
    left,right=stroke('left',220,14),stroke('right',730,-14)
    templates={'face.slim':dict(both=[left,right],left=[left],right=[right])}
    monkeypatch.setattr(axes,'prepare',lambda *a:[templates])
    pair=dict(person=0,id='face.slim',side='both',value=82)
    def patch(*settings):
        return dict(axes=dict(master=d['state']['master'],values=list(settings)))
    preview=clean_preview(d,patch(pair))
    saved=cmd(d,actor='user',patch=patch(pair))
    row=saved['state']['axes'][0]
    assert row['version']==2 and row['gain']==axes.response(82) and len(row['strokes'])==2
    split=clean_preview(saved,patch(dict(pair,side='left',value=-90),dict(pair,side='right')))
    assert split['state']['axes'][1]['strokes']==[row['strokes'][1]]
    monkeypatch.setattr(axes,'prepare',lambda *a:pytest.fail('history must not refit'))
    full=render(saved,0)
    assert np.array_equal(full,render(preview,0))
    # Direct edits cross an agent pin and a zero mask. A stroke's own
    # lock, the masked agent grid and the separate manual point are retained.
    assert full[215,730,0]>before[215,730,0]+450
    assert full[215,220,0]<before[215,220,0]-450
    assert np.array_equal(full[285,730],before[285,730])
    assert np.array_equal(full[:,430:640],before[:,430:640])
    assert np.array_equal(full[:,640:],render(split,0)[:,640:])
    for x,y,w,h in ((10,0,245,355),(315,117,457,197),(647,175,160,105),(800,351,90,70)):
        assert np.array_equal(full[y:y+h,x:x+w],render(saved,rect=(x,y,w,h)))
    undo=cmd(saved,'undo','user')
    assert np.array_equal(before,render(undo,0))
    assert np.array_equal(full,render(cmd(undo,'redo','user'),0))


def test_composite_portrait_mask_history_and_regions(d,monkeypatch):
    from app import portrait_axes as axes
    from app.portrait_recipes import Book
    from app.portrait_fx import Matte
    book=Book(316,np.array([1.,0.]),1025,641)
    book.move('style.bold',(245,211),111,109,(11,0))
    alpha=np.zeros((641,1025),'uint8')
    alpha[120:260,642:719]=255
    mask=Matte(alpha)
    book.light('style.bold',(687,209),138,130,mask,'tone',5)
    book.light('lines.neck',(931,502),40,32,mask,'crease',.35)
    assert 'lines.neck' not in book.rows and mask.key is None
    monkeypatch.setattr(axes,'prepare',lambda *a:[book.rows])
    bold=dict(id='style.bold',person=0,side='both',value=67)
    def patch(*items):
        return dict(axes=dict(master=d['state']['master'],values=list(items)))
    with pytest.raises(ValueError,match='同一预设组'):
        clean_preview(d,patch(bold,dict(bold,id='style.youthful')))
    before=render(d,0)
    preview=clean_preview(d,patch(bold))
    saved=cmd(d,actor='user',patch=patch(bold))
    axis,=saved['state']['axes']
    assert axis['version']==3 and axis['model']=='face' and axis['lenses']
    assert axis['paints'][0]['mask']==mask.key and mask.key
    monkeypatch.setattr(axes,'prepare',lambda *a:pytest.fail('saved layers must not need detection'))
    after=render(saved,0)
    assert np.array_equal(after,render(preview,0))
    assert after[211,245,0]<before[211,245,0]-300
    assert after[209,687,0]>before[209,687,0]+500
    assert np.array_equal(after[209,761],before[209,761])
    assert np.array_equal(after[150:376,74:872],render(saved,rect=(74,150,798,226)))
    assert np.array_equal(tifffile.imread(export(saved,'tif')['path']),after)
    restored=cmd(saved,'undo','user')
    assert np.array_equal(render(restored,0),before)
    assert np.array_equal(render(cmd(restored,'redo','user'),0),after)


def test_portrait_filter_tile_halo():
    from app.portrait_fx import paint
    rgb=np.random.default_rng(5).random((393,551,3),dtype=np.float32)
    actions=[dict(op=op,params=(.5,0,0),area=[267,217,259,197,1,0,.56],side='both')
             for op in ('smooth','volume','shine','balance','texture','tone')]
    axes=[dict(person=0,id='finish.cream',pitch=.86,gain=.6,paints=actions)]
    args=(rgb,axes,551,393,dict(w=551,h=393))
    assert np.allclose(paint(*args),paint(*args,block=146),rtol=0,atol=2e-6)


def test_pose_guard_and_separate_models(d,monkeypatch):
    from app import portrait_axes as axes
    from app.portrait_recipes import pose_recipes
    p=np.ones((33,3))
    p[[0,11,12,23,24,25,26,27,28],:2]=[
        [465,88],[391,164],[535,164],[408,339],[513,339],
        [415,446],[499,447],[424,589],[505,595]]
    p[[13,14,15,16],2]=0
    body=pose_recipes(p,1025,641)
    assert 'body.waist' in body and 'body.leg_length' in body and 'body.arm' not in body
    p[28,2]=.14
    assert 'body.leg_length' not in pose_recipes(p,1025,641)
    assert not pose_recipes(p,1025,641,single=False)
    monkeypatch.setattr(axes,'prepare',lambda master,meta,kind:[body] if kind=='pose' else [{}])
    req=dict(master=d['state']['master'],values=[dict(person=0,id='body.waist',side='both',value=70)])
    shaped=clean_preview(d,dict(axes=req))
    assert shaped['state']['axes'][0]['model']=='pose'
    assert not np.array_equal(render(shaped,0),render(d,0))


def test_portrait_free_text_and_refine_baseline(d):
    from app import portrait
    axes=[dict(id='style.fresh',person=0,side='both',value=53,version=3,model='face')]
    options=[dict(group='修脸 · 脸型',label='少年感',side='both',value=53),
             dict(group='修脸 · 面部',label='黄金侧颜',side='both',value=35)]
    guide=portrait.guidance(options)
    context=portrait.request_context(axes,options,guide,0,'','修形')
    assert context['mode']=='refine' and context['applied']==[0] and context['pending']==[1]
    assert context['baseline']==axes
    assert portrait.request_context(axes,options,guide,1,'','修形')['pending']==[0,1]
    data=dict(intent(d,'edit'),tool='修形',portraitModel='face',prompt='有点英气，保留肤质，不要幼态')
    public,created=bridge.enqueue(data,'free-portrait-test')
    assert created and not public['portrait'] and 'photoGuidance' not in public
    ticket=bridge.claim(key=data['id'],thread='free-portrait-test')
    assert 'portraitGuide' not in ticket['photoGuidance']
    ctx=ticket['photoGuidance']['portraitContext']
    assert ctx['mode']=='free' and not ctx['applied'] and not ctx['pending']
    assert ctx['model']=='face' and '修脸 · 脸型' in ctx['library']
    assert list(ctx['references']['features'])==['style.bold']
    assert not (portrait._TERMS.keys()-portrait.FEATURES.keys())


def test_portrait_direction_preferences_and_agent_snapshot(d):
    from app import portrait_preferences as prefs
    def setting(level,amount):
        return dict(uid='face.slim',level=level,amount=amount,detail=120)
    saved=[setting(50,110),setting(50,155),setting(50,70),setting(-25,64)]
    with db(True) as c:
        c.execute('INSERT OR REPLACE INTO portrait_taste VALUES(1,?,?)',(5,dump(saved)))
    try:
        assert prefs.gains()=={('face.slim',False):(1.1,1.2),('face.slim',True):(.64,1.2)}
        event=dict(intent(d,'edit'),tool='修形',prompt='自然一点，保留原本脸型')
        public,_=bridge.enqueue(event,'taste-free-test')
        assert not public['portrait'] and 'taste' not in public
    finally:
        with db(True) as c:c.execute('DELETE FROM portrait_taste')
    assert prefs.gains()=={}
    ticket=bridge.claim(key=event['id'],thread='taste-free-test')
    context=ticket['photoGuidance']['portraitContext']
    assert context['mode']=='free' and not context['applied'] and not context['pending']
    assert context['taste']['revision']==5
    assert [v['strength'] for v in context['taste']['preferences']]==[1.1,.64]
    assert get(d['meta']['id'])['rev']==d['rev']
    bridge.finish(event['id'],ticket['lease'],'cancelled')


def test_fitted_branches_and_mesh_round_trip(d,monkeypatch):
    from app import portrait_atlas as atlas, portrait_axes as axes, portrait
    from app.portrait_assets import transient,put as stash
    signed={k for k,f in portrait.FEATURES.items() if f.get('ends')}
    assert len(signed)==47 and signed-set(atlas.ROUTES)==set(atlas.REVERSE)
    for uid in signed-set(atlas.REVERSE):
        positive,negative=atlas.sources(uid),atlas.sources(uid,True)
        assert positive and negative and {n for n,_ in positive}.isdisjoint(n for n,_ in negative)
    assert len({tuple(atlas.sources(uid)) for uid in ('style.fresh','style.bold','style.youthful')})==3
    assert len(set(atlas.ROUTES)|set(atlas.MIX)|{'contour.balance_chin'})==69
    with transient({}):
        x=np.zeros((50,50,2),'float16')
        x[10:40,10:40,0]=.001
        asset=stash(x)
        mesh=dict(asset=asset,origin=(12,20),side='left',pitch=2.,weight=1.)
        layer=dict(id='face.slim',side='left',person=0,version=4,model='face',value=50,
                   pitch=2.,meshes=[mesh],gain=.5,basis=[0.,1.],vertical=1.,tuning=[1.,1.],
                   lenses=[],paints=[],strokes=[])
        _,l,t,f=next(atlas.mesh_grids([layer]))
        assert (l,t)==(12,20)
        assert f[25,25,0]==0 and f[25,25,1]==pytest.approx(.176,abs=.001)
        assert not f[0,0].any()
        d['state']['axes']=[layer]
        monkeypatch.setattr(axes,'prepare',lambda *a:pytest.fail('frozen layer must replay'))
        assert axes.resolve(d,dict(master=d['state']['master'],values=[
            dict(person=0,id='face.slim',side='left',value=50)]))==[layer]
        assert portrait.request_context([layer],[],None,0,'','修形')['baseline'][0]['tuning']==[1.,1.]


def test_direct_response_and_v1_split_without_refitting(d,monkeypatch):
    from app import portrait_axes as axes
    samples=np.array([axes.response(k) for k in range(-100,101)])
    assert samples[0]==-1 and samples[-1]==1 and samples[100]==0
    assert np.all(np.diff(samples)>0) and np.allclose(samples,-samples[::-1])
    monkeypatch.setattr(axes,'prepare',lambda *a:pytest.fail('preserve an untouched historical side'))
    old=dict(id='eye.width',side='both',person=0,value=46)
    d['state']['axes']=[dict(old,pulls=[dict(x=x,y=130,r=25,dx=2) for x in [120,180,330,390]])]
    result=axes.resolve(d,dict(master=d['state']['master'],values=[dict(old,side='right')]))
    assert [p['x'] for p in result[0]['pulls']]==[330,390]
    assert len(d['state']['axes'][0]['pulls'])==4


def test_portrait_guide_frozen_and_private(d,monkeypatch):
    from app import portrait, prompts
    import mcp_bridge
    item=dict(group='修脸 · 脸型',label='幼态',value=35)
    data=dict(intent(d,'edit'),portrait=[item],prompt='保留下巴',preset='jaw')
    key=data['id']
    uid='style.youthful'
    original=portrait.FEATURES[uid]['goal']
    strength=portrait.FEATURES[uid]['technical']['strength']
    radius=portrait.FEATURES[uid]['calibration']['radius']
    assert mcp_bridge.pc_portrait_features(uid)['features'][0]['goal']==original
    public,created=bridge.enqueue(data,'this-chat')
    assert created and 'photoGuidance' not in public
    monkeypatch.setitem(portrait.FEATURES[uid],'goal','later revision')
    monkeypatch.setitem(portrait.FEATURES[uid]['technical'],'strength','later formula')
    monkeypatch.setitem(portrait.FEATURES[uid]['calibration'],'radius',0)
    assert bridge.enqueue(data,'this-chat')==(public,False)
    assert not bridge.claim(key=key,thread='another-chat')
    claimed=bridge.claim(key=key,thread='this-chat')
    guide=claimed['photoGuidance']['portraitGuide']
    assert list(guide['features'])==[uid] and guide['features'][uid]['goal']==original
    assert guide['version']==4 and guide['features'][uid]['technical']['strength']==strength
    assert guide['features'][uid]['calibration']['radius']==radius>0
    assert set(guide['geometry']['face']['paths'])=={'oval','brow','eye','iris','nose'}
    assert guide['selections'][0]['q']==.014 and guide['targets']
    assert guide['selections'][0]['reference']==1.4 and claimed['prompt']=='保留下巴'
    assert 'portraitGuide' not in prompts.current()
    for visible in (bridge.recent(data['doc'],'this-chat'),bridge.dispatch_status(key),
                    bridge.finish(key,claimed['lease'],'failed','test')):
        assert 'portraitGuide' not in dump(visible) and original not in dump(visible)
        assert strength not in dump(visible)
    # A ticket queued before the feature catalog remains readable as originally sent.
    old,_=bridge.enqueue(dict(data,id=uuid.uuid4().hex))
    with db(True) as c:
        c.execute("UPDATE inbox SET data=json_remove(data,'$._photoGuidance.portraitGuide') WHERE id=?",(old['id'],))
    read=bridge.claim(key=old['id'])
    assert 'portraitGuide' not in read['photoGuidance'] and read['portrait']==old['portrait']
    bridge.finish(old['id'],read['lease'],'failed','test')

def test_portrait_legacy_retry_and_shared_panel(d):
    data=dict(intent(d,'edit'),preset='jaw',prompt='')
    bridge.enqueue(data)
    # Simulate a persisted ticket from a previous WebUI version.
    with db(True) as c:c.execute("UPDATE inbox SET data=json_remove(data,'$.portrait') WHERE id=?",(data['id'],))
    old,created=bridge.enqueue(data)
    assert not created and old['preset']=='jaw' and old['portrait']==[]
    choice=dict(group='美肤',label='磨皮',value=40)
    with pytest.raises(Conflict):bridge.enqueue(dict(data,portrait=[choice]))
    bridge.finish(data['id'],status='cancelled',cancel_thread='')
    with pytest.raises(ValueError):bridge.enqueue(dict(intent(d,'edit'),prompt='',portrait=[]))
    panel,_=bridge.enqueue(dict(intent(d),preset='磨皮',portrait=[choice]))
    shared=bridge.claim('panel',panel['id'])
    assert not shared['portrait'] and not shared['preset'] and 'photoGuidance' not in shared
    bridge.finish(panel['id'],shared['lease'],'cancelled')

def test_portrait_limits():
    context=dict(client='test',doc='test',rev=1,tool='修形')
    choice=dict(group='组'*48,label='项'*32,value=100,side='right',direction='增'*32)
    choices=[dict(choice,value=-100),dict(choice,value=0)]+[choice]*254
    assert len(bridge.Context(**context,portrait=choices).portrait)==256
    for invalid in (None,{},choices+[choice]):
        with pytest.raises(ValueError):bridge.Context(**context,portrait=invalid)
    for k,invalid in dict(group=['','组'*49],label=[' ','项'*33],direction=['','增'*33],
                          side=['other'],value=[-101,101,True,1.5,'25'],extra=[1]).items():
        for v in invalid:
            with pytest.raises(ValueError):bridge.Context(**context,portrait=[{**choice,k:v}])

@pytest.mark.parametrize('selection',[{},dict(portrait=[dict(group='修脸 · 脸型',label='柔和轮廓',value=25,side='both',direction='增强')])])
def test_panel_submit_is_scoped_and_commits_once(tmp_path,monkeypatch,selection):
    from fastapi.testclient import TestClient
    from app import server,dispatch
    from threading import Event
    sent=Event()
    deliveries=[]
    def send(key,thread,port):
        deliveries.append((key,thread,port))
        sent.set()
        return 'queued'
    monkeypatch.setattr(dispatch,'deliver',send)
    monkeypatch.setattr(server.live,'enabled',True)
    path=tmp_path/'panel.tif'
    tifffile.imwrite(path,np.full((64,64,3),127,dtype='uint8'),photometric='rgb')
    a,b=str(uuid.uuid4()),str(uuid.uuid4())
    def agent(thread):return {'X-Agent':server.APIKEY,'X-PC-Thread':thread}
    def panel(out):return {'X-PC-Panel':out['codexPanel']['target']['url'].split('#pc=')[1]}
    with TestClient(server.app,base_url=server.live.url,headers={'X-PC':'1'}) as client:
        client.cookies.set('pc'+str(server.PORT),server.COOKIE)
        def post(route,data,h):return client.post('/api/'+route,json=data,headers=h)
        def overview(h):return client.get('/api/bridge/overview',headers=h).json()['items']
        d=post('link',{'path':str(path)},agent(a)).json()
        doc=d['meta']['id']
        left=panel(d)
        right=panel(client.get('/api/doc/'+doc+'?compact=1',headers=agent(b)).json())
        assert left!=right
        assert client.get('/api/bridge/connection',headers=left).json()['panelBound']
        assert not client.get('/api/bridge/connection',headers={'X-PC-Thread':a}).json()['panelBound']
        assert 'codexPanel' not in client.get('/api/doc/'+doc,headers=left).json()
        body=dict(intent(d,'edit'),preset='soft',prompt='',tool='修形',**selection)
        key=body['id']
        bad={'X-PC-Panel':'expired'}
        assert post('bridge/submit',body,bad).status_code==409
        assert post('bridge/submit',body,left).json()['status']=='queued'
        assert sent.wait(3)
        assert overview(left)[0]['status']=='queued' and not overview(left)[0]['unread']
        assert not overview(right) and not overview(bad)
        context=dict(client=uuid.uuid4().hex,doc=doc,rev=d['rev'],tool='修形',**selection)
        assert post('bridge/context',context,left).json()['ok']
        current=client.get('/api/bridge/contexts',headers=agent(a)).json()[0]
        assert current['client']==context['client'] and current['portrait']==selection.get('portrait',[])
        assert not client.get('/api/bridge/contexts',headers=agent(b)).json()
        def previous(headers,rev):
            return client.get('/api/bridge/portrait-draft/'+doc+'?rev='+str(rev),headers=headers).json()
        assert previous(left,d['rev'])==(dict(person=0,portrait=context['portrait']) if selection else None)
        assert previous(right,d['rev']) is None and previous(bad,d['rev']) is None
        assert previous(left,d['rev']+1) is None
        assert post('bridge/submit',body,left).status_code==200
        assert post('bridge/submit',dict(body,id=uuid.uuid4().hex),left).status_code==409
        assert deliveries==[(key,a,server.PORT)]
        assert post('bridge/submit',body,right).status_code==409
        assert post('bridge/cancel/'+key,{},right).status_code==409
        assert post('bridge/finish',dict(id=key,lease='',status='cancelled'),agent(b)).status_code==409
        assert not client.get('/api/bridge/recent/'+doc,headers=right).json()
        assert get(doc)['rev']==d['rev']
        assert post('bridge/claim',{'key':key},left).status_code==403
        assert post('bridge/claim',{'key':key},agent(b)).json() is None
        assert post('bridge/claim',{},agent(a)).json() is None
        job=post('bridge/claim',{'key':key},agent(a)).json()
        assert job['preset']=='soft' and '_channel' not in job
        assert job['portrait']==current['portrait']
        assert overview(left)[0]['status']=='running' and not overview(left)[0]['unread']
        assert post('bridge/seen/'+key,{},left).status_code==409
        assert post('bridge/finish',dict(id=key,lease='wrong',status='cancelled'),agent(b)).status_code==409
        assert post('bridge/claim',{'key':key},agent(a)).json() is None
        assert bridge.dispatch_status(key,'codex_unavailable')['status']=='running'
        ticket=dict(id=key,lease=job['lease'],receipt='ok')
        native=dict(base=d['rev'],op='preset',kind='soft')
        assert post('change/'+doc,native,left).status_code==400
        assert post('change/'+doc,dict(native,event=ticket),agent(a)).status_code==400
        change=dict(base=d['rev'],op='edit',patch={'develop':{'exposure':.15}},event=ticket)
        assert post('change/'+doc,change,agent(a)).json()['rev']==d['rev']+1
        assert post('change/'+doc,change,agent(a)).status_code==409
        receipt=client.get('/api/bridge/recent/'+doc,headers=left).json()[0]
        assert receipt['status']=='done' and receipt['receipt']=='ok'
        assert receipt['portrait']==job['portrait']
        assert '_channel' not in receipt and 'lease' not in receipt
        assert overview(left)==[dict(doc=doc,id=key,rev=d['rev'],status='done',unread=True,updated=receipt['updated'])]
        assert not overview(right) and not overview({})
        for other in [right,bad,{}]:
            assert post('bridge/seen/'+key,{},other).status_code==409
        assert overview(left)[0]['unread']
        for _ in range(2):assert post('bridge/seen/'+key,{},left).json()=={'ok':True}
        assert not overview(left)

def test_parallel_chat_dispatch_and_background_completion(d,monkeypatch):
    from fastapi.testclient import TestClient
    from app import server,dispatch
    from threading import Event
    other=add(dict(d['meta'],id=uuid.uuid4().hex[:20]))
    chats={str(uuid.uuid4()):d,str(uuid.uuid4()):get(other)}
    started={t:Event() for t in chats}
    release=Event()
    def deliver(key,thread,port):
        started[thread].set()
        release.wait(10)
        return 'queued'
    monkeypatch.setattr(dispatch,'deliver',deliver)
    with TestClient(server.app,base_url=server.live.url,headers={'X-PC':'1'}) as client:
        client.cookies.set('pc'+str(server.PORT),server.COOKIE)
        jobs={}
        try:
            for thread,photo in chats.items():
                panel={'X-PC-Panel':server.live.panel_key(thread)}
                job=intent(photo,'edit')
                assert client.post('/api/bridge/submit',json=job,headers=panel).status_code==200
                assert started[thread].wait(3) # The first dispatcher is still busy.
                jobs[thread]=bridge.claim('edit',job['id'],thread=thread)
            for thread,photo in chats.items():
                assert [i['doc'] for i in bridge.overview(thread)['items']]==[photo['meta']['id']]
                assert bridge.overview(thread)['items'][0]['status']=='running'
                cmd(photo,event=jobs[thread],patch={'develop':{'exposure':.2}})
                assert bridge.overview(thread)['items'][0]['unread']
        finally:
            release.set()

def test_competing_chats_only_one_photo_commit_and_unread(d):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    def start(thread,photo):
        item,_=bridge.enqueue(intent(photo,'edit'),thread)
        return bridge.claim('edit',item['id'],thread=thread)
    a,b=str(uuid.uuid4()),str(uuid.uuid4())
    jobs={t:start(t,d) for t in [a,b]}
    ready=Barrier(2)
    def race(thread):
        ready.wait(timeout=5)
        try:cmd(d,event=jobs[thread],patch={'develop':{'exposure':.2}})
        except Conflict:return False
        return True
    with ThreadPoolExecutor(max_workers=2) as pool:
        result=list(pool.map(race,[a,b]))
    assert sum(result)==1
    winner,loser=(a,b) if result[0] else (b,a)
    doc=d['meta']['id']
    old=jobs[winner]['id']
    assert get(doc)['rev']==d['rev']+1
    assert not bridge.overview(loser)['items']
    assert bridge.dispatch_status(jobs[loser]['id'])['status']=='superseded'
    assert bridge.overview(winner)['items'][0]['id']==old
    current=get(doc)
    new=start(winner,current)
    cmd(current,event=new,patch={'develop':{'exposure':.3}})
    assert bridge.seen(old,winner) is None
    assert bridge.overview(winner)['items'][0]['id']==new['id']
    assert bridge.seen(new['id'],winner)==doc
    assert not bridge.overview(winner)['items']

def test_only_successful_edit_commits_create_notices(d):
    thread=str(uuid.uuid4())
    for status in ['done','cancelled','failed']:
        item,_=bridge.enqueue(intent(d,'edit'),thread)
        job=bridge.claim('edit',item['id'],thread=thread)
        bridge.finish(item['id'],job['lease'],status,'Reply only')
        assert not bridge.overview(thread)['items']
    item,_=bridge.enqueue(intent(d,'edit'),thread)
    job=bridge.claim('edit',item['id'],thread=thread)
    with pytest.raises(ValueError):cmd(d,event=job,patch={'develop':{'exposure':200}})
    assert bridge.overview(thread)['items'][0]['status']=='running'
    assert not bridge.overview(thread)['items'][0]['unread']
    with db(True) as c:c.execute('UPDATE inbox SET expires=0 WHERE id=?',(item['id'],))
    assert not bridge.overview(thread)['items']

def test_bound_edit_cancellation_stale_and_timeout(d):
    thread=str(uuid.uuid4())
    def queued():return bridge.enqueue(intent(d,'edit'),thread)[0]['id']
    key=queued()
    bridge.finish(key,status='cancelled',cancel_thread=thread)
    assert bridge.dispatch_status(key,'codex_unavailable')['status']=='cancelled'
    assert not bridge.claim('edit',key,thread=thread)
    key=queued()
    with db(True) as c:c.execute("UPDATE inbox SET at=0 WHERE id=?",(key,))
    assert next(r for r in bridge.recent(d['meta']['id'],thread) if r['id']==key)['receipt']=='codex_timeout'
    assert bridge.dispatch_status(key)['receipt']=='codex_timeout'
    assert not bridge.claim('edit',key,thread=thread)
    key=queued()
    cmd(d,patch={'develop':{'exposure':.3}})
    assert not bridge.claim('edit',key,thread=thread)
    assert bridge.dispatch_status(key)['status']=='superseded'

def test_isolated_panel_turn(d):
    key=d['meta']['id']
    job,_=bridge.enqueue(intent(d))
    lease=bridge.claim('panel',job['id'])
    assert bridge.claim('panel',job['id']) is None
    desc=designer.describe(d,lease)
    assert all(k not in json.dumps(desc) for k in [key,d['state']['master'],lease['lease'],'test.jpg'])
    panel=designer.compile_panel(d,dict(pads=[dict(x='develop.temperature',y='develop.exposure',label=dict(zh='光',en='Light'))],sliders=['develop.saturation'],overlay=False))
    latest=cmd(d,patch={'develop':{'exposure':.75}})
    assert bridge.finish(job['id'],lease['lease'],panel=panel)['status']=='done'
    saved=get(key)
    assert saved['rev']==latest['rev'] and saved['visual']==latest['visual']
    assert len(history(key))==2 and saved['scenes'][0]['nodes'][2]['by']=='develop.exposure'
    assert saved['ui'][0]['bind']=='develop.saturation'
    assert 'lease' not in bridge.recent(key)[0]
    with pytest.raises(Conflict):bridge.finish(job['id'],lease['lease'],panel=panel)

def test_portrait_designer(d):
    d=cmd(d,'design',plan=proposal())
    target=dict(category='face',section='脸型',label='轮廓 & "柔和" <Reset />',bind='warp.slant')
    assert designer.describe(d,{'tool':'调色'})['labels']['warp.slant']=='斜向轮廓'
    panel=designer.compile_panel(d,dict(portraits=[target,target],sliders=['warp.slant'],widgets=['WarpEditor']))
    job,_=bridge.enqueue(intent(d))
    lease=bridge.claim('panel',job['id'])
    assert bridge.finish(job['id'],lease['lease'],panel=panel)['status']=='done'
    saved=get(d['meta']['id'])
    assert saved['ui']==[dict(type='Portrait',**target,min=-1,max=1,step=.01,unit='')] and not saved['scenes']
    assert saved['rev']==d['rev'] and saved['visual']==d['visual']
    mixed=designer.compile_panel(d,dict(portraits=[target],sliders=['develop.exposure'],widgets=['CompareView']))
    assert [b['type'] for b in parse_panel(mixed['text'],plan=d['state']['warp'])]==['Portrait','Slider','CompareView']
    assert designer.compile_panel(d,dict(widgets=['WarpEditor']))['text']=='<WarpEditor />'
    for invalid in ([],[{}],[target]*17,[{'section':'眼睛'}],[{'category':'face','section':'肤质'}],
                    [{'bind':'warp.unknown'}],[dict(target,max=1.5)],[dict(target,step=-1)]):
        with pytest.raises(ValueError):designer.compile_panel(d,dict(portraits=invalid))

def test_designer_live_sliders_only(d):
    single=designer.compile_panel(d,dict(sliders=['develop.exposure']))
    assert parse_panel(single['text'])==[dict(type='Slider',bind='develop.exposure',min=-5,max=5,step=.05)]
    custom={'params':{'lift':.3}}
    d['state']['custom']=custom
    d['ui']=parse_panel('<Slider bind="custom.lift" label="提拉" min="0" max="1" step=".02" />',custom)
    live=designer.compile_panel(d,dict(portraits=[dict(category='skin',section='面部提拉',bind='custom.lift')]))
    control=parse_panel(live['text'],custom)[0]
    assert (control['label'],control['min'],control['max'],control['step'])==('提拉',0,1,.02)
    with pytest.raises(ValueError):designer.compile_panel(d,dict(portraits=[dict(bind='custom.lift',max=2)]))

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
    for attack in [{'bx':'__proto__.x'},{'sx':0},{'bx':'layers.1.opacity'},{'by':'develop.temperature'},{'minY':-900},{'sx':float('nan')},{'html':'<b>'}]:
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
    operation=dict(event=lease,patch={'develop':{'exposure':1.5}})
    bridge.finish(a['id'],status='cancelled',cancel_thread='')
    with pytest.raises(Conflict):cmd(d,**operation)
    assert get(item['doc'])['rev']==d['rev']
    new,_=bridge.enqueue(intent(d,'edit'))
    lease=bridge.claim('edit',new['id'])
    with pytest.raises(ValueError):cmd(d,event=lease,patch={'develop':{'exposure':200}})
    assert bridge.recent(item['doc'])[0]['status']=='running'
    edited=cmd(d,event=lease,patch={'develop':{'exposure':1}})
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


def test_preview_gpu_display_and_mask(monkeypatch):
    from app import compute,icc
    rng=np.random.default_rng(6)
    src=rng.integers(0,65536,(273,321,3),dtype=np.uint16)
    mask=rng.integers(0,65536,src.shape[:2],dtype=np.uint16)
    monkeypatch.setenv('PHOTOCORE_DEVICE','cpu')
    assert compute.try_preview(src) is None
    linear=icc.convert(src,'srgb','linear-rec2020',np.float32)
    expected=_preview_mask_cpu(linear,mask)
    monkeypatch.setenv('PHOTOCORE_DEVICE','gpu')
    gpu=compute.try_preview(src)
    if gpu is None:
        assert os.getenv('PHOTOCORE_REQUIRE_GPU')!='1',compute.status()
        pytest.skip('No OpenCL preview on this host')
    assert np.max(np.abs(gpu-linear))<1e-6
    out=compute.try_preview(gpu,(mask,.35,-8))
    assert out.dtype==np.uint16 and cv.absdiff(out,expected).max()<=12
    wide=rng.uniform(-.15,1.5,src.shape).astype('float32')
    assert cv.absdiff(compute.try_preview(wide),icc.convert(wide,'linear-rec2020','srgb')).max()<=12


def test_preview_gpu_layer_cache_and_order(d,monkeypatch):
    from app import compute,media
    rng=np.random.default_rng(24)
    mask=Mask(asset=media.put(rng.integers(0,65536,(641,1025),dtype=np.uint16)))
    img=media.put(rng.integers(0,65536,(641,1025,3),dtype=np.uint16))
    layers=[Layer(name=mode,mask=mask,mode=mode,rgb=img if i==1 else None,
                  color='#4499bb',opacity=.71).model_dump()
            for i,mode in enumerate(['normal','screen','multiply'])]
    d['state']['layers']=layers
    monkeypatch.setenv('PHOTOCORE_DEVICE','gpu')
    before=compute.status().get('previewLayers',0)
    for i in range(3):
        if i==1:
            layers.reverse()
            layers[0]['opacity']=.21
        if i==2:
            layers[0]['mask']['invert']=True
            layers[2]['color']='#73ccda'
        hits=compute.status()['cacheHits']
        preview=render(dict(d,_interactive=True),512)
        status=compute.status()
        if status.get('previewLayers',0)==before:
            assert os.getenv('PHOTOCORE_REQUIRE_GPU')!='1',status
            pytest.skip('No OpenCL layer preview on this host')
        if i==1:assert status['cacheHits']>=hits+6
        assert status['previewLayers']==before+3*(i+1)
        assert cv.absdiff(preview,render(d,512)).max()<=3
        assert compute.status()['previewLayers']==status['previewLayers']
    monkeypatch.setenv('PHOTOCORE_DEVICE','cpu')
    assert np.array_equal(render(dict(d,_interactive=True),512),render(d,512))


def _preview_mask_cpu(linear,mask):
    from app import pixels,icc
    h,w=mask.shape
    rgb=pixels._local(None,linear,(0,0,w,h),.35,-8,np.empty(0,np.float32),0,0,None,None,(0,0,0,0),mask)
    return icc.convert(rgb,'linear-rec2020','srgb')


def test_preview_raw_transport_scope_and_fallback(d,monkeypatch):
    from app import compute,server
    from types import SimpleNamespace as NS
    doc=d['meta']['id']
    req=NS(state=NS(actor='user',live=False))
    body=dict(edge=389,draft=True,format='rgba',patch=dict(tone=dict(localEV=.7),mask=dict(invert=True)))
    seen=[]
    def unavailable(*args):
        seen.append(True)
        return None
    monkeypatch.setattr(compute,'try_preview',unavailable)
    monkeypatch.setenv('PHOTOCORE_DEVICE','cpu')
    result=server.view(doc,body,req)
    assert result.headers['X-Render-Quality']=='draft' and seen
    seen.clear()
    exact=render(clean_preview(d,body['patch']),389)
    assert not seen
    rgba=np.frombuffer(result.body,np.uint8).reshape(*exact.shape[:2],4)
    assert np.all(rgba[:,:,3]==255)
    assert np.array_equal(rgba[:,:,:3],cv.convertScaleAbs(exact,alpha=1/257.))
    for override in [dict(draft=False),dict(edge=1400),dict(canvas='display-p3'),
                     dict(rect=[1,2,5,5]),dict(source='proof')]:
        with pytest.raises(ValueError,match='RGBA'):server.view(doc,{**body,**override},req)
    req.state.actor='agent'
    with pytest.raises(ValueError,match='RGBA'):server.view(doc,body,req)
    assert server.view(doc,{**body,'format':'jpg'},req).headers['X-Render-Quality']=='final'
    assert not seen and get(doc)['rev']==d['rev']


def test_rt_resident_preview_scale_change(d):
    from app import rawtherapee as rt
    assert rt.WORKER.is_file()
    stage=rt.staged
    stage.close()
    def draft(value,edge=512,moving=False):
        return rt.develop(d['meta'],d['state'],value,draft=edge,moving=moving)['_draft']
    try:
        original=draft({'exposure':.4})
        proc=stage.proc
        assert not (stage.dir/'preview.rgb').exists() and not (stage.dir/'frame.pp3').exists()
        before=stage.frames
        assert np.array_equal(original,draft({'exposure':.4})) and stage.frames==before
        assert max(draft({'exposure':.4},864).shape)==864 and stage.proc is proc
        draft({'temperature':5300},moving=True)
        assert stage.white_dirty
        draft({'temperature':5300})
        assert stage.action=='white' and not stage.white_dirty and stage.proc is proc
    finally:
        stage.close()
    assert stage.shared is None


def test_rt_background_history_and_quality(d,monkeypatch):
    import app.rawtherapee as rt
    from app import state
    key=d['meta']['id']
    real=rt.quality.run
    def unexpected(*a,**kw):raise AssertionError('A gesture must never invoke full development')
    monkeypatch.setattr(rt.quality,'run',unexpected)
    a=cmd(d,actor='user',background=True,patch={'develop':{'exposure':.55}})
    b=cmd(a,actor='user',background=True,patch={'develop':{'contrast':8}})
    assert b['state']['develop']['exposure']==.55 and b['state']['develop']['contrast']==8
    assert not b['state']['master'] and b['state']['rt']['pending']
    assert b['rev']==d['rev']+2
    with pytest.raises(Conflict):cmd(d,actor='user',background=True,patch={'develop':{'exposure':1}})
    with pytest.raises(Conflict):cmd(d,patch={'develop':{'exposure':1}})
    with pytest.raises(ValueError):cmd(b,actor='user',background=True,patch={'develop':{'exposure':10}})
    undo=cmd(b,'undo',actor='user',background=True)
    assert undo['head']==a['head'] and undo['state']==a['state']
    redo=cmd(undo,'redo',actor='user',background=True)
    assert redo['head']==b['head']
    monkeypatch.setattr(rt.quality,'run',real)
    state.materialize(a)
    assert get(key,resolve=False)['state']==b['state']
    ready=get(key)
    assert ready['head']==b['head'] and ready['rev']==redo['rev']
    assert not rt.pending(ready['state'])
    full=clean_preview(d,{'develop':{'exposure':.55,'contrast':8}})
    assert ready['state']['master']==full['state']['master']
    assert ready['state']['rt']['wide']==full['state']['rt']['wide']
    assert get(key,a['head'])['state']['develop']['contrast']==d['state']['develop']['contrast']
    agent=cmd(ready,background=True,patch={'develop':{'exposure':.55}})
    assert not rt.pending(agent['state'])


def test_rt_background_queue(d,monkeypatch):
    import asyncio
    from app import rt_jobs,state
    a=cmd(d,actor='user',background=True,patch={'develop':{'exposure':.25}})
    b=cmd(a,actor='user',background=True,patch={'develop':{'exposure':.75}})
    queue=rt_jobs.DevelopQueue(delay=.01)
    ran=[];events=[]
    async def notify(message):events.append(message)
    def fail(doc,stop):
        ran.append(doc['head'])
        raise ValueError('render failed')
    async def check():
        real=state.materialize
        monkeypatch.setattr(state,'materialize',fail)
        queue.track(a,notify);queue.track(b,notify)
        await asyncio.gather(*queue.tasks)
        assert ran==[b['head']] and events[-1]['error']=='render failed'
        again=get(b['meta']['id'],resolve=False)
        queue.track(again,notify)
        assert again['rtError']=='render failed' and not queue.tasks
        monkeypatch.setattr(state,'materialize',real)
        queue.track(b,notify,retry=True)
        await asyncio.gather(*queue.tasks)
        assert not events[-1]['error'] and not queue.jobs
        assert not get(b['meta']['id'],resolve=False)['state']['rt'].get('pending')
        await queue.close()
    asyncio.run(check())


def test_rt_background_superseded_while_running(d,monkeypatch):
    import asyncio,threading
    from concurrent.futures import CancelledError
    from app import rt_jobs,state
    a=cmd(d,actor='user',background=True,patch={'develop':{'exposure':.25}})
    started=threading.Event()
    cancelled=[]
    events=[]
    real=state.materialize
    def render(doc,stop):
        if doc['head']==a['head']:
            started.set()
            assert stop.wait(5)
            cancelled.append(doc['head'])
            raise CancelledError()
        real(doc,stop)
    async def notify(message):events.append(message)
    async def check():
        queue=rt_jobs.DevelopQueue(delay=0)
        queue.track(a,notify)
        assert await asyncio.to_thread(started.wait,5)
        b=cmd(a,actor='user',background=True,patch={'develop':{'exposure':.85}})
        queue.track(b,notify)
        await asyncio.gather(*queue.tasks)
        assert cancelled==[a['head']]
        assert [e['head'] for e in events]==[b['head']] and not events[0]['error']
        latest=get(b['meta']['id'],resolve=False)
        assert latest['state']['develop']['exposure']==.85 and latest['state']['rt']['wide']
        await queue.close()
    monkeypatch.setattr(state,'materialize',render)
    asyncio.run(check())


def test_fast_rt_never_falls_back_to_full_processing(d,monkeypatch):
    import app.rawtherapee as rt
    monkeypatch.setattr(rt.staged,'available',lambda:False)
    with pytest.raises(ValueError,match='预览'):
        clean_preview(d,{'develop':{'exposure':.25}},draft=576)
    assert get(d['meta']['id'])['head']==d['head']


def test_rt_single_master_restart_and_legacy_read(d,monkeypatch):
    from app import media,icc,rawtherapee as rt
    before=set(media.OBJECTS.glob('*.npy'))
    d=cmd(d,patch={'develop':{'exposure':.613}})
    obj=d['state']
    wide=obj['rt']['wide']
    assert obj['master']==media.display_key(wide)
    assert set(media.OBJECTS.glob('*.npy'))-before=={media.blob(wide)}
    assert not list(rt.quality.dir.rglob('*.tif'))
    assert not list(rt.quality.dir.rglob('*.pp3'))
    rt.quality.close()
    d=get(d['meta']['id'])
    expected=icc.convert(array(wide),'linear-rec2020','srgb')
    assert np.array_equal(render(d,0,source='base'),expected)
    assert np.array_equal(render(d,441),cv.resize(expected,media.size_fit(1025,641,441),interpolation=cv.INTER_AREA))
    assert not list(media.CACHE.glob(obj['master']+'*'))
    assert set(media.OBJECTS.glob('*.npy'))-before=={media.blob(wide)}
    old=deepcopy(obj)
    old['rt']['master']=old['master']=media.put(expected)
    validate(old,d['meta'])
    assert np.array_equal(render(dict(d,state=old),0),expected)
    old['rt']['master']=old['master']=media.display_key(old['master'])
    with pytest.raises(ValueError):validate(old,d['meta'])
    def unexpected(*args,**kwargs):pytest.fail('Linear output must not load a display master')
    monkeypatch.setattr(media,'_view',unexpected)
    assert np.array_equal(render(d,0,linear=True),array(wide))


def test_rt_native_cancel_discards_incomplete_frame(d,monkeypatch):
    import threading
    from concurrent.futures import CancelledError
    from app import rawtherapee as rt,icc
    stage=rt.quality
    m,s=d['meta'],d['state']
    pending=rt.defer(m,s,{'exposure':.371})
    stop=threading.Event()
    original=icc.convert
    def interrupt(*args,**kwargs):
        result=original(*args,**kwargs)
        if kwargs.get('out') is not None:stop.set()
        return result
    with monkeypatch.context() as ctx:
        ctx.setattr(icc,'convert',interrupt)
        with pytest.raises(CancelledError):
            rt.resolve(m,{**s,**pending},stop)
    assert stage.proc is None and stage.shared is None
    result=rt.resolve(m,{**s,**pending})
    assert stage.last['cold'] and result['develop']['exposure']==.371
    prior=stage.proc
    other=rt.develop(m,s,{'exposure':.372})
    assert other['master']!=result['master'] and stage.proc is prior and not stage.last['cold']
    assert stage.last['loadMs']==0 and get(m['id'])['rev']==d['rev']


def test_float_post_operation_gpu_reuses_capacity_only(monkeypatch):
    from app import compute,pixels
    rng=np.random.default_rng(752)
    mask=rng.integers(0,65536,(321,401),dtype=np.uint16)
    def adjust(src):
        return pixels._local(None,src,(0,0,401,321),.3,-5,np.empty(0,np.float32),
                             0,0,None,None,(0,0,0,0),mask)
    for _ in range(2):
        frame=rng.uniform(-.2,1.2,(321,401,3)).astype('float32')
        monkeypatch.setenv('PHOTOCORE_DEVICE','cpu')
        cpu=adjust(frame)
        monkeypatch.setenv('PHOTOCORE_DEVICE','gpu')
        n=compute.status()['frames']
        gpu=adjust(frame)
        if compute.status()['frames']==n:
            assert os.getenv('PHOTOCORE_REQUIRE_GPU')!='1',compute.status()
            pytest.skip('OpenCL unavailable')
        assert np.array_equal(cpu,gpu)


def test_rt_recipe_replay_and_validation(d,monkeypatch):
    import app.rawtherapee as rt
    opts={'exposure':.7,'contrast':5,'vibrance':12,'highlights':10,'sharpenAmount':80}
    trial=clean_preview(d,{'develop':opts})
    assert trial['state']['rt']['icc']=='RTv4_Rec2020'
    assert np.array_equal(render(trial,0),array(trial['state']['master']))
    assert array(trial['state']['rt']['wide']).dtype==np.float32
    def miss(*args):raise AssertionError('Unexpected rtengine cache miss')
    monkeypatch.setattr(rt.quality,'run',miss)
    first=cmd(d,'develop',settings=opts)
    assert first['state']==trial['state']
    recipe=rt.recipe(first['state']['rt']['recipe']).decode()
    replay=cmd(first,patch={'develop':{'pp3':recipe}})
    assert replay['state']['rt']['profile']=='imported'
    assert np.array_equal(render(first,0),render(replay,0))
    for patch in ({'develop':{'pp3':'[Crop]\nEnabled=true'}},{'tone':{'ev':1}},{'rt':{}},
                  {'master':d['state']['master']},{'grade':{}},{'develop':{'demosaic':'amaze'}}):
        with pytest.raises(ValueError):cmd(replay,patch=patch)
    assert get(d['meta']['id'])['head']==replay['head']
    tampered=deepcopy(first['state'])
    tampered['develop']['exposure']=1.1
    with pytest.raises(ValueError):validate(tampered,d['meta'])


def test_rt_failure_does_not_commit(d,monkeypatch,tmp_path):
    import app.rawtherapee as rt
    monkeypatch.setattr(rt,'WORKER',tmp_path/'missing.exe')
    with pytest.raises(ValueError,match='RawTherapee'):cmd(d,patch={'develop':{'exposure':.918}})
    original=Path(d['meta']['path'])
    changed=tmp_path/'changed.tif'
    changed.write_bytes(b'changed')
    with pytest.raises(ValueError,match='指纹'):
        rt.develop({**d['meta'],'path':str(changed)},d['state'],{'exposure':.918})
    assert get(d['meta']['id'])['head']==d['head'] and filehash(original)==d['meta']['hash']


def test_reference_sources_have_no_local_edits(d):
    from app.server import develop_info
    new=cmd(d,patch={'develop':{'exposure':.3},'mask':{'invert':True},'tone':{'localEV':1}})
    info=develop_info(d['meta']['id'],True)
    assert info['settings']==new['state']['develop']
    assert info['numeric']['exposure']['unit']=='EV'
    assert info['profile']=='neutral' and 'pp3' in info
    for src in ('standard','neutral','unclipped'):
        clean={**new,'state':State(**rawtherapee.reference_state(new,src)).model_dump()}
        assert np.array_equal(render(clean,0),render(d,0))
    assert get(d['meta']['id'])['head']==new['head']
