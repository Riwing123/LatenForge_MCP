"""Opt-in on a local research photo. Run in an isolated, disposable studio."""
from pathlib import Path
import json
import sqlite3
import sys
from time import perf_counter
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright
from scripts.qa_studio import temporary_studio
from photocore import ROOT


def source(root):
    if len(sys.argv)>1:
        return Path(sys.argv[1])
    with ZipFile(ROOT/'.runtime/calibration/neutral_front.zip') as photos:
        file = next(n for n in sorted(photos.namelist()) if n.endswith('.jpg') and not n.startswith('__'))
        photo = root/'test.jpg'
        photo.write_bytes(photos.read(file))
        return photo


with temporary_studio() as (root,s), sync_playwright() as pw:
    start = s.link(source(root))
    doc = start['meta']['id']
    w,h = start['meta']['w'],start['meta']['h']
    plan = dict(title='existing',controls=[dict(id='part',label='part',value=.86,
                pulls=[dict(x=.5*w,y=.10*h,r=.08*w,dx=2)])])
    old = s.edit(doc,start['rev'],patch={'warp':plan})
    rev = old['rev']
    before = s.view(doc,head=old['head'],edge=820)
    # Seed a small historical V1 record only inside this disposable fixture.
    # Production endpoints intentionally reject client-authored geometry.
    db = root/'Library.pcore'/'project.sqlite'
    assert s.port!=7926 and db.is_file() and db.parent.resolve()==Path(s.request('doctor')['project'])
    legacy = [dict(person=0,id='mouth.width',side='both',value=-36,pulls=[
        dict(x=.45*w,y=.56*h,r=.04*w,dx=3),dict(x=.55*w,y=.56*h,r=.04*w,dx=-3)])]
    with sqlite3.connect(db) as conn:
        row = conn.execute('SELECT state FROM revisions WHERE doc=? AND id=?',(doc,old['head'])).fetchone()
        conn.execute('UPDATE revisions SET state=? WHERE doc=? AND id=?',
                     (json.dumps(dict(json.loads(row[0]),axes=legacy)),doc,old['head']))
    conn.close()
    original = s.view(doc,head=old['head'],edge=820)
    browser = pw.chromium.launch(channel='chrome',headless=True)
    page = browser.new_page(locale='zh-CN',viewport={'width':1260,'height':950})
    page.set_default_timeout(15000)
    calls,errors = [],[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.on('request',lambda r:calls.append(r.url))
    page.on('response',lambda r:errors.append((r.url,r.status)) if r.status>=400 else None)
    def button(name):
        return page.get_by_role('button',name=name,exact=True)
    def saved(delta):
        expect(page.locator('.stamp')).to_have_text(f'已保存 · V{rev+delta}')
        d = s.get(doc)
        assert d['rev']==rev+delta and d['state']['warp']==old['state']['warp']
        return d['state']['axes']
    try:
        page.goto(s.url[:-4]+'?doc='+doc)
        t = perf_counter()
        button('修形').click()
        expect(button('直接调节')).to_have_count(0)
        expect(button('Codex 方案')).to_have_count(0)
        expect(button('按住预览新版')).to_be_enabled(timeout=19000)
        warm = perf_counter()-t
        expect(page.locator('.portraitSummary')).to_have_count(0)
        upgrade = button('按住预览新版')
        upgrade.hover()
        def refitting(r):
            return r.url.endswith('/view/'+doc) and r.request.post_data_json.get('patch',{}).get('axes',{}).get('refit')==0
        with page.expect_response(refitting) as refitted:
            page.mouse.down()
        assert refitted.value.ok
        page.mouse.up()
        assert saved(0)==legacy
        button('应用新版').click()
        fitted = saved(1)
        assert fitted[0]['version']==4 and fitted[0]['value']==-36 and fitted[0]['id']=='mouth.width'
        assert original!=s.view(doc,edge=820)
        expect(upgrade).to_have_count(0)
        page.get_by_title('撤销 (Ctrl Z)').click()
        assert saved(2)==legacy and original==s.view(doc,edge=820)
        button('重置此人修形').click()
        assert not saved(3) and before==s.view(doc,edge=820)
        rev+=3
        button('面部').click()
        jaw = page.locator('.directPicker').get_by_role('slider',name='下颌',exact=True)
        taper = page.locator('.directPicker').get_by_role('slider',name='V脸',exact=True)
        expect(taper).to_have_attribute('min','-100')
        expect(page.locator('[data-feature="face.jaw_width"] .axisEnds')).to_have_text('收窄加宽')
        expect(jaw).to_have_value('0')
        jaw.scroll_into_view_if_needed()
        box = jaw.bounding_box()
        page.mouse.move(box['x']+.5*box['width'],box['y']+.5*box['height'])
        page.mouse.down()
        def draft(r):
            return r.url.endswith('/view/'+doc) and 'axes' in r.request.post_data_json.get('patch',{})
        t = perf_counter()
        with page.expect_response(draft) as frame:
            page.mouse.move(box['x']+.15*box['width'],box['y']+.5*box['height'])
        assert frame.value.ok and frame.value.request.post_data_json['draft']
        assert frame.value.request.post_data_json['edge']>=896
        preview = perf_counter()-t
        page.wait_for_timeout(740)
        assert s.get(doc)['rev']==rev
        page.mouse.up()
        axes = saved(1)
        assert len(axes)==1 and axes[0]['side']=='both' and axes[0]['value']<0
        component='meshes' if axes[0].get('meshes') else 'strokes'
        assert axes[0]['version']==4 and len(axes[0][component])==2
        assert s.view(doc,edge=820)!=before
        compare = button('按住对比')
        compare.hover()
        with page.expect_response(lambda r:draft(r) and not r.request.post_data_json['patch']['axes']['values']) as frame:
            page.mouse.down()
        assert frame.value.ok
        expect(compare).to_have_attribute('aria-pressed','true')
        page.mouse.up()
        expect(compare).to_have_attribute('aria-pressed','false')
        assert saved(1)==axes
        button('画面左').click()
        jaw.fill('32')
        split = saved(2)
        assert {v['side']:v['value'] for v in split}=={'left':32,'right':axes[0]['value']}
        assert next(v for v in split if v['side']=='right')[component]==[axes[0][component][1]]
        button('眼睛').click()
        page.locator('.directPicker').get_by_role('slider',name='眼宽',exact=True).fill('40')
        assert len(saved(3))==3
        page.get_by_title('撤销 (Ctrl Z)').click()
        assert saved(4)==split
        button('重置此人修形').click()
        assert not saved(5)
        assert before==s.view(doc,edge=820)
        page.set_viewport_size({'width':390,'height':800})
        direct = page.locator('.directPicker')
        expect(direct).to_be_visible()
        for label in ('面部','眼睛','眉毛','鼻子','嘴型'):
            direct.get_by_role('button',name=label,exact=True).click()
            expect(direct.get_by_role('slider').first).to_be_visible()
            assert direct.evaluate('node=>node.scrollWidth<=node.clientWidth+1'), label
        page.set_viewport_size({'width':1260,'height':950})
        button('修脸').click()
        button('脸型').click()
        button('英气').click()
        expect(button('英气')).to_have_attribute('aria-pressed','true')
        bold, = saved(6)
        assert bold['id']=='style.bold' and bold['version']==4
        assert (len(bold['meshes'])>1 or (bold['lenses'] and bold['strokes'])) and bold['paints']
        initial = s.view(doc,edge=820)
        assert initial!=before
        direct.get_by_role('slider',name='英气 · 强度',exact=True).fill('72')
        assert saved(7)[0]['value']==72 and s.view(doc,edge=820)!=initial
        button('少年感').click()
        fresh, = saved(8)
        assert fresh['id']=='style.fresh' and (fresh['meshes'] or fresh['lenses'])
        button('美肤').click()
        button('肤质').click()
        button('水光肌').click()
        layered=saved(9)
        assert len(layered)==2 and layered[-1]['paints'][0]['mask']
        expect(button('发送')).to_be_enabled()
        assert not any(url.endswith('/bridge/submit') for url in calls)
        assert sum('/portrait-axes/' in url for url in calls)==1
        # This isolated studio is deliberately NOT bound to a real chat.
        expect(page.get_by_text('未绑定对话 · 仅排队')).to_be_visible()
        def send(prompt,receipt):
            page.get_by_role('textbox',name='发给 Codex',exact=True).fill(prompt)
            with page.expect_response('**/api/bridge/submit') as response:
                button('发送').click()
            event=response.value.json()
            assert 'photoGuidance' not in event and event['prompt']==prompt
            claimed=s.next_event(key=event['id'])
            context=claimed['photoGuidance']['portraitContext']
            assert context['model']=='face'
            assert [a['id'] for a in context['baseline']]==[a['id'] for a in layered]
            s.finish(claimed,receipt)
            expect(page.locator('.receipt').first).to_contain_text(receipt)
            assert saved(9)==layered
            return event,context
        event,context=send('','QA refine')
        assert len(event['portrait'])==2 and context['mode']=='refine'
        assert context['applied']==[0,1] and not context['pending']
        event,context=send('保留本人特点，更英气一点，不要幼态','QA free')
        assert event['portrait']==[] and not event['preset'] and context['mode']=='free'
        assert list(context['references']['features'])==['style.bold']
        button('修脸').click()
        direct.get_by_role('slider',name='少年感 · 强度',exact=True).fill('0')
        assert saved(10)==layered[1:]
        button('美肤').click()
        button('肤色').click()
        even=direct.get_by_role('slider',name='肤色统一',exact=True)
        even.fill('31')
        assert len(saved(11))==2
        button('暖白').click()
        assert len(saved(12))==3
        expect(even).to_have_value('31')
        button('原图').click()
        assert len(saved(13))==2
        expect(even).to_have_value('31')
        assert sum(url.endswith('/bridge/submit') for url in calls)==2
        assert not errors, errors
        print(f'PASS legacy preview + refit, warm {warm:.2f}s, jaw preview {preview:.3f}s, split sides, undo, reset, style switch, skin overlay and existing plan')
    finally:
        browser.close()
