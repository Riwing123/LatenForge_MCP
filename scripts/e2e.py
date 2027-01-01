"""Requires a running scripts.qaserver on port 7927 and system Playwright with Chrome."""
from pathlib import Path
import json,time,sys,tempfile
from playwright.sync_api import sync_playwright,expect
from photocore import Studio,ROOT
s=Studio(7927)
assert Path(s.request('doctor')['project']).resolve()==ROOT/'.runtime/Qa-RT.pcore'
row=s.docs()[0];k=row['id'];at=lambda:s.get(k)
if not s.catalog(q=row['name'])['items']:
    import shutil
    sample=ROOT/'.runtime'/'qa-sources'
    sample.mkdir(exist_ok=True)
    target=sample/Path(row['name']).name
    if not target.exists():shutil.copyfile(row['path'],target)
    s.index(sample)
def edit(op,**kw):return s.edit(k,at()['rev'],op,**kw)
if not at()['paused']:edit('reset')
with sync_playwright() as pw:
    b=pw.chromium.launch(channel='chrome',headless=True)
    p=b.new_page(locale='zh-CN',viewport={'width':1440,'height':900})
    p.set_default_timeout(34000)
    errors=[]
    p.on('pageerror',lambda e:errors.append(str(e)))
    p.on('response',lambda res:print('HTTP',res.status,res.url,flush=True) if res.status>=400 else None)
    btn=lambda text:p.get_by_role('button',name=text,exact=True)
    def shot(name):p.screenshot(path=str(ROOT/'.runtime'/('qa-'+name+'.jpg')),type='jpeg',quality=86)
    def step(text):
        print(text,flush=True);btn(text).click()
    def saved(rev=None):
        if rev is None:rev=at()['rev']
        expect(p.locator('.stamp')).to_have_text('已保存 · V'+str(rev),timeout=40000)
    def commit(text):
        n=at()['rev'];step(text);saved(n+1)
    def slide(label,value):
        n=at()['rev']
        bar=p.get_by_role('slider',name=label,exact=True)
        bar.fill(str(value));bar.press('Tab');saved(n+1)
    try:
        p.goto('http://127.0.0.1:7927/')
        p.locator('.frame img').first.wait_for()
        if at()['paused']:commit('恢复');edit('reset')
        saved()
        p.get_by_title('打开本地图库').click()
        p.get_by_placeholder('搜索文件名').fill(row['name'])
        p.locator('.contact button').first.wait_for()
        p.locator('.contact button').filter(has_text=row['name']).click()
        p.locator('.library').wait_for(state='detached')
        saved()
        slide('曝光',.45);assert at()['state']['develop']['exposure']==.45
        n=at()['rev'];p.keyboard.press('Control+z');saved(n+1);assert at()['state']['develop']['exposure']==0
        p.keyboard.press('Control+Shift+z');saved(n+2)
        slider=p.get_by_role('slider',name='曝光',exact=True).bounding_box()
        n=at()['rev']
        frames=set()
        x=slider['x']+slider['width']*.57;y=slider['y']+slider['height']/2
        p.mouse.move(x,y);p.mouse.down()
        for i in range(20):
            p.mouse.move(x+i*2,y)
            p.wait_for_timeout(24)
            frames.add(p.locator('.frame img').first.get_attribute('src'))
        p.mouse.up()
        saved(n+1);print('drag frames',len(frames))
        assert len(frames)>1
        step('1:1');p.get_by_text('原尺寸采样').wait_for()
        p.get_by_title('适应画布').click();step('对比');p.locator('.split').wait_for();step('对比')
        step('蒙版')
        preview=p.locator('.frame').bounding_box()
        x=preview['x']+.47*preview['width'];y=preview['y']+.55*preview['height']
        p.mouse.click(x,y);commit('生成选区 · 1')
        assert at()['state']['mask']['asset']
        step('补选');n=at()['rev'];p.mouse.move(x,y);p.mouse.down();p.mouse.move(x+19,y+19,steps=8);p.mouse.up();saved(n+1)
        assert len(at()['state']['mask']['strokes'])==1
        commit('头发');commit('优化边缘');commit('ViTMatte 精细抠图');shot('hair')
        step('图层');commit('添加填充')
        slide('不透明度',43);p.get_by_label('混合模式').select_option('multiply')
        p.wait_for_timeout(300);assert at()['state']['layers'][0]['mode']=='multiply'
        step('修形')
        # UI selections only set the Codex intent. Exercise the editing tools
        # below with explicit SDK fixtures, never by sending a real chat request.
        def choose(label,kind):
            before=at()['rev']
            step(label)
            expect(btn(label)).to_have_attribute('aria-pressed','true')
            assert at()['rev']==before
            edit('preset',kind=kind)
            saved(before+1)
        choose('收拢下颌','jaw')
        expect(p.get_by_text('控制点 · 2')).to_be_visible()
        step('下颌 A 1')
        p.get_by_text('原尺寸采样').wait_for();shot('face')
        slide('水平位移',5);assert at()['state']['points'][0]['dx']==5
        step('美体');step('局部');choose('舒展肩线','shoulders')
        assert len(at()['state']['points'])==4
        step('嘴型');choose('饱满唇形','lips')
        assert len(at()['state']['points'])==6
        step('接管');expect(p.locator('.stamp')).to_have_text('已接管')
        try:edit('reset')
        except ValueError as e:assert '接管' in str(e)
        else:raise AssertionError('agent should have been paused')
        commit('恢复')
        step('智能面板')
        edit('ui',mode='replace',text=(ROOT/'examples/portrait.panel').read_text(encoding='utf8'))
        saved();btn('修正人物分区').wait_for()
        edit('ui',mode='append',text='<Slider bind="points.0.dx" label="下颌左" min="-50" max="50" />')
        saved();slide('下颌左',8);assert at()['state']['points'][0]['dx']==8
        # A pure layout update arriving during a manual draft must preserve the unsaved value.
        p.get_by_role('slider',name='选区饱和度').fill('16')
        edit('ui',mode='append',text='## 试验追加')
        p.get_by_text('试验追加').wait_for()
        p.wait_for_timeout(850)
        assert at()['state']['tone']['localSat']==16
        edit('ui',mode='append',text='## 新工具'+chr(10)+'<Slider bind="develop.temperature" label="新色温" />')
        saved();slide('新色温',5700)
        assert at()['state']['develop']['temperature']==5700
        shot('panel')
        edit('reset');saved()
        hints=dict(sensitiveTo=['luminance'],controls={
            'custom.lift':dict(target='明度调整',dependsOn=['custom.pivot']),
            'custom.pivot':dict(target='明度调整')})
        s.install(k,at()['rev'],ROOT/'examples/curve.py',{'pivot':.4,'lift':0},
                  (ROOT/'examples/curve.panel').read_text(encoding='utf8'),panel_hints=hints)
        saved()
        order=p.get_by_label('整体调色顺序',exact=True)
        expect(order).to_have_value('before')
        snap=at()
        t0=time.perf_counter()
        step('生成智能面板')
        expect(p.get_by_text('明度调整',exact=True)).to_be_visible(timeout=5000)
        print('Local panel click to visible ms',round((time.perf_counter()-t0)*1000))
        assert at()['rev']==snap['rev'] and at()['panelRev']==snap['panelRev']+1
        step('试调检查')
        expect(btn('试调检查')).to_be_enabled()
        assert at()['rev']==snap['rev'] and at()['panelReview']['frames']<=6
        shot('check')
        p.get_by_label('发给 Codex').fill('明度中心 + 明度偏移，曝光')
        t0=time.perf_counter()
        step('生成智能面板')
        expect(p.locator('.pc-figure')).to_contain_text('明度中心',timeout=5000)
        print('Named controls click to visible ms',round((time.perf_counter()-t0)*1000))
        expect(p.locator('.pc-figure')).to_contain_text('明度偏移')
        assert at()['rev']==snap['rev'] and at()['panelRev']==snap['panelRev']+2
        shot('quick-pad')
        step('生成智能面板')
        expect(p.get_by_role('slider',name='明度偏移')).to_be_visible(timeout=5000)
        order.select_option('after');saved(snap['rev']+1)
        step('调色')
        expect(order).to_have_value('after')
        step('智能面板')
        p.keyboard.press('Control+z');saved(snap['rev']+2)
        expect(order).to_have_value('before')
        saved();slide('明度偏移',20)
        assert at()['state']['custom']['params']['lift']==20
        p.wait_for_timeout(1200);shot('plugin')
        edit('reset');saved()
        # Old recipes stay available. The manual LUT control is independent of built-in looks.
        for item in s.request('luts')['items']:
            if item['name'] in ('test-red','qa-red','replace','qa-blue','qa-folder'):
                s.request('luts/'+item['asset']+'/remove',{})
        edit('film',kind='negative',strength=.55);saved()
        step('调色')
        expect(p.locator('.tabs button')).to_have_text(['智能','专业'])
        expect(p.locator('.looks')).to_have_count(0)
        expect(p.get_by_role('slider',name='LUT 强度')).to_have_value('55')
        slide('对比度',8)
        assert at()['state']['look']['strength']==.55
        def import_cube(name, payload):
            n=at()['rev']
            with p.expect_file_chooser() as chooser:step('导入 LUT (.cube)')
            chooser.value.set_files(dict(name=name,mimeType='text/plain',buffer=payload))
            saved(n+1)
            expect(p.locator('.lutControls .line span')).to_have_text(Path(name).stem)
        cube=b'LUT_3D_SIZE 2\n1 0 0\n0 0 0\n1 1 0\n0 1 0\n1 0 1\n0 0 1\n1 1 1\n0 1 1\n'
        import_cube('test-red.cube',cube)
        slide('LUT 强度',42)
        look=at()['state']['look']
        assert look['strength']==.42 and look['afterCustom']
        shot('lut')
        import_cube('replace.CUBE',cube.replace(b'1 0 0',b'0 0 1',1))
        assert at()['state']['look']['strength']==1
        n=at()['rev']
        step('LUT 库')
        expect(btn('test-red')).to_be_visible()
        assert Path(p.get_by_label('本地目录',exact=True).input_value())==ROOT/'.runtime/Qa-RT.pcore/luts'
        step('重命名 test-red')
        p.get_by_label('LUT 名称').fill('qa-red')
        step('保存名称')
        expect(btn('qa-red')).to_be_visible()
        with p.expect_file_chooser() as chooser:step('导入 LUT (.cube)')
        chooser.value.set_files([dict(name=name,mimeType='text/plain',buffer=body) for name,body in [
            ('duplicate.cube',cube),('qa-blue.cube',cube.replace(b'1 0 0',b'0 1 1',1))]])
        expect(p.locator('.lutLibrary [role=status]')).to_have_text('新增 1 · 重复 1 · 失败 0')
        with tempfile.TemporaryDirectory(dir=ROOT/'.runtime') as folder:
            target=Path(folder)/'nested'
            target.mkdir()
            (target/'qa-folder.CUBE').write_bytes(cube.replace(b'1 0 0',b'1 1 0',1))
            (target/'ignored.txt').write_text('ignore')
            with p.expect_file_chooser() as chooser:step('导入文件夹')
            chooser.value.set_files(folder)
            expect(btn('qa-folder')).to_be_visible()
        assert at()['rev']==n and at()['state']['look']['name']=='replace'
        shot('lut-library')
        p.get_by_placeholder('搜索 LUT').fill('QA-RED')
        expect(btn('qa-red')).to_be_visible()
        expect(btn('qa-blue')).to_have_count(0)
        step('LUT 库')
        commit('移除 LUT')
        assert at()['state']['look'] is None and at()['state']['develop']['contrast']==8
        expect(p.locator('.lutControls .slider')).to_have_count(0)
        shot('color')
        step('历史');p.locator('.revision').first.wait_for()
        step('导出');p.locator('.exportBox button[type=submit]').click()
        p.locator('.toast a').wait_for()
        step('调色');p.get_by_title('下一张').click()
        expect(p.locator('.source')).to_contain_text(s.docs()[1]['name'])
        p.reload();expect(p.locator('.source')).to_contain_text(s.docs()[1]['name'])
        next_id=s.docs()[1]['id']
        n=s.get(next_id)['rev']
        step('调色');step('LUT 库');step('qa-red');saved(n+1)
        assert s.get(next_id)['state']['look']=={**look,'name':'qa-red','strength':1}
        step('移出 LUT 库 qa-red');step('确认移出')
        expect(btn('qa-red')).to_have_count(0)
        expect(p.locator('.lutControls .line span')).to_have_text('qa-red')
        assert s.get(next_id)['rev']==n+1 and s.get(next_id)['state']['look']['asset']==look['asset']
        p.keyboard.press('Control+z');saved(n+2)
        assert not errors,errors
        print('PASS Web UI + API + dynamic worker',flush=True)
    except:
        shot('error');print(errors,p.locator('body').inner_text()[-600:],flush=True);raise
    finally:b.close()
