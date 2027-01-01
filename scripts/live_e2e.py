"""Run against scripts.qaserver. Never change the main project's documents."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from photocore import ROOT,Studio

s=Studio(7927,thread='30c11a9f-c298-4504-a10d-e7063654b739')
assert Path(s.request('doctor')['project']).resolve()==ROOT/'.runtime/Qa-RT.pcore'
rows=s.docs()
a,b=(row['id'] for row in rows[:2])
urls={doc:s.get(doc,True)['codexPanel']['target']['url'] for doc in (a,b)}
errors=[]
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='chrome',headless=True)
    context=browser.new_context(locale='zh-CN',viewport={'width':1440,'height':900})
    def page(doc):
        p=context.new_page()
        p.set_default_timeout(12000)
        p.on('pageerror',lambda error:errors.append(str(error)))
        p.goto(urls[doc])
        p.locator('.stamp .online').wait_for()
        p.locator('.frame img').first.wait_for()
        return p
    p=page(a)
    def current(doc):expect(p).to_have_url(urls[doc])
    status=p.locator('.liveStatus')
    frame=p.locator('.agentFrame')
    follow=p.locator('.follow')
    try:
        assert p.request.post(s.url+'progress/'+a,data={'title':'test'},headers={'x-pc':'1'}).status==403
        s.get(b)
        s.docs()
        p.wait_for_timeout(150)
        current(a)
        # An ordinary view has no progress preamble and follows the selected photo.
        d=s.get(b)
        s.view(b,edge=360)
        current(b)
        expect(status).to_contain_text('检查画面')
        s.progress(b,'局部检查',completed=1,total=3)
        expect(status).to_contain_text('1 / 3')
        expect(status.locator('progress')).to_have_attribute('value','1')
        p.reload()
        expect(status).to_contain_text('局部检查')
        expect(status).to_contain_text('1 / 3')
        data=s.view(b,edge=800,patch={'develop':{'exposure':.5}})
        expect(status).to_contain_text('试调预览')
        expect(frame).to_be_visible()
        expect(frame).to_have_js_property('complete',True)
        src=frame.evaluate('image=>image.src')
        assert p.request.get(src).body()==data
        assert p.request.get(src.replace(b,a)).status==404
        s.view(b,rect=[30,45,96,80],format='png',patch={'develop':{'exposure':-.2}})
        expect(frame).to_have_js_property('naturalWidth',96)
        assert s.get(b)['rev']==d['rev']
        p.screenshot(path=str(ROOT/'.runtime/live-qa.jpg'),type='jpeg',quality=84)
        out=s.edit(b,d['rev'],title='调整明度',patch={'develop':{'exposure':.15}})
        expect(p.locator('.stamp')).to_contain_text('V'+str(out['rev']))
        expect(frame).to_have_count(0)
        s.progress(b,'检查完成','done',3,3)
        expect(status).to_contain_text('3 / 3')
        expect(status).to_have_attribute('data-status','done')
        print('Automatic follow, stage recovery, frame reuse and revision refresh PASS',flush=True)
        follow.click()
        expect(follow).to_have_attribute('aria-pressed','false')
        s.view(a,edge=240)
        p.wait_for_timeout(300)
        current(b)
        follow.click()
        p.locator('.bridge input').fill('unsent')
        s.view(a,edge=240)
        p.wait_for_timeout(300)
        current(b)
        expect(p.locator('.bridge input')).to_have_value('unsent')
        p.locator('.bridge input').fill('')
        p.locator('.bridge input').blur()
        p.locator('.take').click()
        expect(p.locator('.stamp')).to_contain_text('已接管')
        try:
            s.view(a,edge=240)
            p.wait_for_timeout(300)
            current(b)
        finally:
            p.locator('.take').click()
            expect(p.locator('.stamp')).to_contain_text('已保存')
        try:
            os.environ['PHOTOCORE_AUTO_UI']='0'
            s.view(a,edge=240)
            p.wait_for_timeout(300)
            current(b)
        finally:os.environ.pop('PHOTOCORE_AUTO_UI')
        q=page(a)
        s.progress(a,'审阅照片')
        expect(q.locator('.liveStatus')).to_contain_text('审阅照片')
        current(b)
        s.progress(a,'审阅照片','done')
        q.close()
        p.bring_to_front()
        p.wait_for_timeout(200)
        try:s.view(a,patch={'develop':{'exposure':200}})
        except ValueError:pass
        else:raise AssertionError('Invalid edit was accepted')
        current(a)
        expect(status).to_have_attribute('data-status','failed')
        p.locator('.language').click()
        expect(follow).to_have_attribute('aria-label','Follow Codex')
        s.view(a,edge=360)
        expect(status).to_contain_text('Inspect photo')
        assert not errors,errors
        print('Tab targeting, pin, unsent draft, pause, quiet mode, failure and locale PASS',flush=True)
    except BaseException:
        p.screenshot(path=str(ROOT/'.runtime/live-error.jpg'))
        print(errors,flush=True)
        raise
    finally:browser.close()
