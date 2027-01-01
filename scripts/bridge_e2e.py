"""Chrome → intent → SDK → document/receipt, and concurrent, data-only panel generation."""
import json,sys,time,uuid
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from photocore import ROOT,Studio

s=Studio(7927,thread='')
assert Path(s.request('doctor')['project']).resolve()==ROOT/'.runtime/Qa-RT.pcore'
doc=s.docs()[0]['id']
def read():return s.get(doc)
def scene(name):return json.loads((ROOT/'examples/panels'/(name+'.json')).read_text(encoding='utf8'))
def poll(test,timeout=12):
    until=time.monotonic()+timeout
    while time.monotonic()<until:
        value=test()
        if value:return value
        time.sleep(.15)
    raise AssertionError('Timed out')
d=s.edit(doc,read()['rev'],'reset')
with sync_playwright() as pw:
    b=pw.chromium.launch(channel='chrome',headless=True)
    page=b.new_page(locale='zh-CN',viewport={'width':1440,'height':900})
    page.set_default_timeout(12000)
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.on('response',lambda r:errors.append((r.url,r.status)) if r.status>=400 else None)
    button=lambda t:page.get_by_role('button',name=t,exact=True)
    def saved(v):expect(page.locator('.stamp')).to_contain_text('V'+str(v))
    def shot(name):page.screenshot(path=str(ROOT/'.runtime'/('bridge-'+name+'.jpg')),type='jpeg',quality=88)
    try:
        page.goto(s.url[:-4]+'?doc='+doc)
        page.locator('.frame img').first.wait_for()
        saved(d['rev'])
        expect(page.get_by_text('未绑定对话 · 仅排队')).to_be_visible()
        assert page.locator('.logo img').evaluate('e=>e.naturalWidth>0')
        assert page.request.post(s.url+'bridge/claim',data={},headers={'x-pc':'1'}).status==403
        shot('initial')
        button('修形').click()
        button('收拢下颌').click()
        expect(button('收拢下颌')).to_have_attribute('aria-pressed','true')
        assert read()['rev']==d['rev'] and read()['state']['points']==[]
        poll(lambda:any(c.get('preset')=='jaw' and c['doc']==doc for c in s.contexts()))
        prompt='QA '+uuid.uuid4().hex[:8]
        page.get_by_label('发给 Codex').fill(prompt)
        button('发送').click()
        ev=poll(lambda:next((v for v in s.events(doc) if v['prompt']==prompt),None))
        assert ev['preset']=='jaw' and ev['rev']==d['rev'] and ev['person']==0 and read()['head']==d['head']
        expect(page.locator('.editStatus')).to_contain_text('排队中')
        expect(page.locator('.strip .picked .editPending')).to_be_visible()
        expect(button('收拢下颌')).to_have_attribute('aria-pressed','false')
        item=s.next_event(key=ev['id'])
        assert item and not s.next_event(key=item['id'])
        expect(page.locator('.receipt').first).to_contain_text('处理中')
        expect(page.locator('.editStatus')).to_contain_text('处理中')
        p={'x':d['meta']['w']*.5,'y':d['meta']['h']*.5,'r':500,'dx':0,'dy':0}
        d=s.apply_event(item,{'patch':{'points':[p]}},'QA · OK')
        saved(d['rev'])
        expect(page.locator('.receipt').first).to_contain_text('QA · OK')
        expect(page.locator('.editStatus')).to_be_hidden()
        expect(page.locator('.strip .picked .editUnread')).to_be_visible()
        smart=page.locator('nav').get_by_role('button',name='智能面板',exact=True)
        smart.click()
        expect(smart).to_have_attribute('aria-pressed','true')
        expect(button('智能')).to_have_class('selected')
        overlay={'id':'pin','label':{'zh':'位置','en':'Pin'},'overlay':True,'nodes':[{'x':p['x'],'y':p['y'],'bx':'points.0.dx','by':'points.0.dy'}],'shapes':[]}
        s.panel(d,[scene('tone'),overlay])
        pin=page.locator('[data-scene="pin"] .pc-handle')
        pin.wait_for()
        button('调色').click()
        expect(button('专业')).to_have_class('selected')
        expect(smart).to_have_attribute('aria-pressed','false')
        expect(pin).to_have_count(0)
        expect(page.locator('.tabs button')).to_have_text(['智能','专业'])
        expect(page.locator('.looks')).to_have_count(0)
        expect(button('导入 LUT (.cube)')).to_be_visible()
        expect(button('LUT 库')).to_be_visible()
        smart.click()
        expect(button('导入 LUT (.cube)')).to_have_count(0)
        expect(button('LUT 库')).to_have_count(0)
        expect(pin).to_be_visible()
        button('调色').click()
        expect(button('专业')).to_have_class('selected')
        button('智能').click()
        expect(smart).to_have_attribute('aria-pressed','true')
        expect(page.locator('nav button[aria-pressed=true]')).to_have_count(1)
        expect(pin).to_be_visible()
        assert read()['rev']==d['rev']
        bb=pin.bounding_box()
        x=bb['x']+bb['width']/2;y=bb['y']+bb['height']/2
        page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+12,y+9,steps=5);page.mouse.up()
        saved(d['rev']+1)
        d=read()
        assert d['state']['points'][0]['dx']>0 and d['state']['points'][0]['dy']>0
        print('PASS intent, ownership, WebSocket, photo overlay',flush=True)
        handle=page.locator('[data-scene="tone"] .pc-handle')
        bb=handle.bounding_box()
        x=bb['x']+bb['width']/2;y=bb['y']+bb['height']/2
        page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+24,y-12,steps=6)
        s.panel(d,[scene('balance')])
        page.wait_for_timeout(880)
        assert read()['rev']==d['rev'] and handle.count()==1
        page.mouse.up();saved(d['rev']+1)
        page.locator('[data-scene="balance"]').wait_for()
        d=read()
        assert d['state']['develop']['saturation']>0 and d['state']['develop']['exposure']>0
        button('EN').click()
        expect(button('Color')).to_be_visible()
        page.reload();expect(button('Color')).to_be_visible()
        saved(d['rev']);page.locator('.frame img').first.wait_for();shot('english')
        for title in ['Mask','Shape','Layers','Develop','History','Color','Smart panel']:
            button(title).click()
            expect(button(title)).to_have_attribute('aria-pressed','true')
            if title=='Color':
                expect(button('Import LUT (.cube)')).to_be_visible()
                button('LUT library').click()
                expect(button('Import folder')).to_be_visible()
                assert page.locator('.lutControls').evaluate('e=>e.scrollWidth<=e.clientWidth')
            assert page.locator('body').evaluate('e=>e.scrollWidth<=innerWidth')
        expect(page.locator('.tabs button')).to_have_text(['Smart','Pro'])
        button('中').click()
        print('PASS in-flight layout change, one gesture = one commit, zh/en',flush=True)
        if '--live' in sys.argv:
            page.get_by_label('发给 Codex').fill('制作色温与曝光的双轴面板，保留对比度。')
            button('生成智能面板').click()
            job=poll(lambda:next((v for v in s.events(doc) if v['kind']=='panel' and v['rev']==d['rev']),None))
            d=s.edit(doc,d['rev'],patch={'tone':{'contrast':23}})
            saved(d['rev'])
            status=poll(lambda:next((v for v in s.events(doc) if v['id']==job['id'] and v['status'] not in ('queued','running')),None),185)
            assert status['status']=='done',status['receipt']
            page.locator('[data-scene="pad-0"]').wait_for()
            out=read()
            assert (out['head'],out['visual'],out['rev'])==(d['head'],d['visual'],d['rev'])
            assert out['panelRev']==d['panelRev']+1 and out['state']['develop']['contrast']==23
            print('PASS live panel_designer with simultaneous edit',flush=True)
            shot('live')
        for w,h in [(390,844),(768,960),(1280,720)]:
            page.set_viewport_size(dict(width=w,height=h))
            page.wait_for_timeout(350)
            assert page.locator('body').evaluate('e=>e.scrollWidth<=innerWidth')
            assert page.locator('nav').evaluate('e=>e.scrollWidth<=e.clientWidth && e.scrollHeight<=e.clientHeight')
            button('调色').click()
            expect(button('导入 LUT (.cube)')).to_be_in_viewport()
            button('LUT 库').click()
            expect(button('导入文件夹')).to_be_visible()
            assert page.locator('.lutControls').evaluate('e=>e.scrollWidth<=e.clientWidth')
            button('蒙版').click()
            smart.click()
            expect(button('智能')).to_have_class('selected')
            shot(str(w))
        # A bound tab routes preset-only requests to scripts.qaserver's test
        # consumer. No manual claim and no real Codex conversation are used.
        bound=Studio(7927,thread='30c11a9f-c298-4504-a10d-e7063654b739')
        before=bound.get(doc)
        page.goto(bound.get(doc,True)['codexPanel']['target']['url'])
        expect(page.get_by_text('已绑定当前对话')).to_be_visible()
        button('修形').click()
        button('柔和轮廓').click()
        expect(button('柔和轮廓')).to_have_attribute('aria-pressed','true')
        notice=page.locator('.portraitNotice')
        expect(notice).to_be_visible()
        for term in ('柔和轮廓','照片','发送','Codex','方案'):
            expect(notice).to_contain_text(term)
        expect(notice).not_to_contain_text('排队')
        notice.screenshot(path=str(ROOT/'.runtime'/'portrait-notice.png'))
        assert read()['rev']==before['rev']
        button('发送').click()
        expect(notice).to_be_hidden(timeout=1200)
        expect(page.locator('.receipt').first).to_contain_text(f"QA · auto receipt V{before['rev']}",timeout=10000)
        saved(before['rev']+1)
        after=bound.get(doc)
        assert after['rev']==before['rev']+1 and after['state']['points']==before['state']['points']
        assert after['state']['develop']['exposure']==.12
        page.reload()
        expect(page.get_by_text('已绑定当前对话')).to_be_visible()
        print('PASS bound conversation, automatic QA claim, one commit and reconnect',flush=True)
        assert not errors,errors
        print('PASS bridge',flush=True)
    except Exception:
        print(errors,page.locator('body').inner_text()[:450])
        shot('error')
        raise
    finally:b.close()
