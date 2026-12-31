"""Check the prompt manager on two browser tabs in a fresh, offline QA studio."""
import os, socket, subprocess, tempfile, time
from pathlib import Path
from photocore import ROOT, Studio

def serve():
    import asyncio, sys, threading, uvicorn
    from app.media import np,put
    from app.state import add
    from app import server
    for i in (1,2):
        master=put(np.full((450,300,3),[10000,22000,i*18000],dtype=np.uint16))
        add(dict(id=str(i)*20,name=f'QA-{i}.jpg',w=300,h=450,master=master,raw=False,info={}))
    runner=uvicorn.Server(uvicorn.Config(server.app,host='127.0.0.1',port=server.PORT,log_level='warning',
                                        timeout_graceful_shutdown=2))
    def stop():
        sys.stdin.read()
        runner.should_exit=True
    threading.Thread(target=stop,daemon=True).start()
    with server.keyfile.open('x') as f:f.write(server.APIKEY)
    try:asyncio.run(runner.serve(),loop_factory=asyncio.SelectorEventLoop)
    finally:server.keyfile.unlink(missing_ok=True)

def run(studio,project):
    from playwright.sync_api import expect, sync_playwright
    for _ in range(100):
        try:
            info=studio.request('doctor')
            break
        except OSError:time.sleep(.15)
    else:raise TimeoutError('Prompt QA studio unavailable')
    assert Path(info['project'])==project
    docs=studio.docs()
    key=docs[0]['id']
    errors=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True)
        context=browser.new_context(locale='zh-CN',viewport={'width':1186,'height':974})
        a,b=context.new_page(),context.new_page()
        def button(page,label):
            return page.get_by_role('button',name=label,exact=True)
        def click(label):button(a,label).click()
        def shot(label):
            a.bring_to_front()
            a.screenshot(path=str(ROOT/'.runtime'/f'qa-prompts-{label}.png'))
        def editor(p):
            return p.get_by_label('项目基础工作指令',exact=True)
        def saved():
            expect(a.locator('.pm-saved')).to_be_visible()
        try:
            initial=studio.request('prompts')
            original=initial['original']
            assert initial['settings']['instructions']==original
            assert studio.get(key)['photoGuidance']['instructions']==original
            for p in (a,b):
                p.set_default_timeout(7000)
                p.on('pageerror',lambda e:errors.append(e.stack or str(e)))
                p.goto(studio.url.removesuffix('api/')+'?doc='+key)
                button(p,'调色').click()
                p.get_by_title('放大',exact=True).click()
                zoom=p.locator('.zoomControls button').nth(1).inner_text()
                p.get_by_label('发给 Codex').fill('只移走电线')
                button(p,'系统提示词').click()
                expect(p.locator('.viewer')).to_be_hidden()
                expect(p.locator('.strip')).to_be_hidden()
                expect(p.locator('.bridge')).to_be_hidden()
                expect(p.locator('.promptManager textarea')).to_have_count(1)
                expect(editor(p)).to_have_value(original)
                expect(p.locator('.pm-tool a')).to_have_count(len(initial['tools']))
                expect(p.locator('.pm-tools code')).to_have_count(0)
                assert editor(p).bounding_box()['width']>640
                assert all(x not in p.locator('.promptManager').inner_text() for x in
                           ('全局提示词','默认组合','新建方案','本次生效','启用提示词'))
            a.bring_to_front()
            shot('project')
            assert initial['toolPolicy'] in initial['protocol']
            expect(a.locator('.pm-policy summary')).to_have_text('本地优先，按需使用 ImageGen')
            a.locator('.pm-policy summary').click()
            expect(a.locator('.pm-policy p')).to_have_text(initial['toolPolicy'])
            expect(a.locator('.pm-policy p')).to_contain_text('无需用户点名或另行确认')
            a.locator('.pm-policy summary').click()
            expect(a.locator('.pm-guide')).to_have_count(len(initial['tools']))
            for tool in initial['tools']:
                item=a.locator('.pm-tools li').filter(has=a.get_by_role('link',name=tool['name'],exact=True,include_hidden=True))
                expect(item.locator('dd')).to_have_text([tool[k] for k in ('when','input','output','avoid','fallback')])
            guide=a.locator('.pm-guide').first
            guide.locator('summary').click()
            expect(guide.locator('dl')).to_be_visible()
            expect(guide.locator('dl')).to_contain_text('原尺寸画布')
            a.keyboard.press('ArrowRight')
            a.keyboard.press('Control+z')
            a.get_by_label('显示接口').check()
            expect(a.locator('.pm-tools code')).to_have_count(sum(bool(t['call']) for t in initial['tools']))
            shot('repair')
            guide.locator('summary').click()
            a.locator('.pm-support>summary').click()
            expect(a.get_by_text('ONNX Runtime',exact=True)).to_be_visible()
            expect(a.get_by_text('PyOpenCL',exact=True)).to_be_visible()
            a.locator('.pm-protocol summary').click()
            expect(a.locator('.pm-protocol div')).to_contain_text('ImageGen')
            expect(a.locator('.pm-protocol div')).to_contain_text('codexPanel')
            click('刷新工具状态')
            expect(button(a,'刷新工具状态')).to_be_enabled()
            assert studio.request('prompts')['settings']['revision']==0
            a.locator('.pm-protocol summary').click()
            editor(a).fill('   ')
            expect(button(a,'保存修改')).to_be_disabled()
            click('放弃修改')
            expect(editor(a)).to_have_value(original)
            custom='## 自主修图\n\n保持颜色自然。\n- 不改变当前构图。'
            editor(a).fill(custom)
            a.keyboard.press('Escape')
            expect(a.locator('.viewer')).to_be_visible()
            expect(button(a,'调色')).to_have_attribute('aria-pressed','true')
            expect(a.locator('.source')).to_contain_text(docs[0]['name'])
            expect(a.locator('.zoomControls button').nth(1)).to_have_text(zoom)
            expect(a.get_by_label('发给 Codex')).to_have_value('只移走电线')
            assert studio.get(key)['photoGuidance']['instructions']==original
            click('系统提示词')
            expect(editor(a)).to_have_value(custom)
            editor(a).press('Control+s')
            saved()
            expect(editor(b)).to_have_value(custom)
            assert studio.get(docs[1]['id'])['photoGuidance']['instructions']==custom
            click('返回修图')
            click('发送')
            expect(a.locator('.receipt').first).to_be_visible()
            click('系统提示词')
            editor(b).fill('另一个窗口的草稿')
            editor(a).fill('新的工作指令')
            click('保存修改')
            saved()
            expect(b.locator('.pm-actions')).to_contain_text('其他窗口已更新')
            expect(editor(b)).to_have_value('另一个窗口的草稿')
            expect(button(b,'保存修改')).to_be_disabled()
            button(b,'载入新版本').click()
            expect(editor(b)).to_have_value('新的工作指令')
            ticket=studio.next_event(doc=key)
            assert ticket['prompt']=='只移走电线'
            assert ticket['photoGuidance']['instructions']==custom
            assert ticket['photoGuidance']['toolPolicy']==initial['toolPolicy']
            assert 'heal' in ticket['photoGuidance']['tools']['OpenCV · 局部修复']['call']
            studio.finish(ticket,status='failed',receipt='QA')
            a.reload()
            click('系统提示词')
            expect(editor(a)).to_have_value('新的工作指令')
            click('恢复默认')
            click('取消')
            expect(editor(a)).to_have_value('新的工作指令')
            click('恢复默认')
            click('确认恢复')
            expect(editor(a)).to_have_value(original)
            assert studio.get(key)['photoGuidance']['instructions']=='新的工作指令'
            click('保存修改')
            saved()
            expect(editor(b)).to_have_value(original)
            assert studio.get(key)['photoGuidance']['instructions']==original
            for w,h in ((1440,900),(1186,904),(960,780),(820,840)):
                a.set_viewport_size(dict(width=w,height=h))
                assert a.locator('.pm-scroll').evaluate('el => el.scrollWidth <= el.clientWidth')
                assert a.locator('.pm-catalog').evaluate('el => el.scrollWidth <= el.clientWidth')
                assert editor(a).bounding_box()['height']>300
                shot(str(w))
            a.locator('.pm-top .language').click()
            expect(a.get_by_role('heading',name='System prompts')).to_be_visible()
            expect(a.locator('.pm-policy summary')).to_contain_text('ImageGen as needed')
            a.locator('.pm-policy summary').click()
            expect(a.locator('.pm-policy p')).to_contain_text('No separate request or confirmation is needed')
            a.locator('.pm-policy summary').click()
            guide.locator('summary').click()
            expect(guide.locator('dl')).to_contain_text('A 16-bit repair layer')
            assert a.locator('.pm-catalog').evaluate('el => el.scrollWidth <= el.clientWidth')
            expect(a.get_by_label('Project instructions',exact=True)).to_have_value(original)
            a.get_by_label('Project instructions',exact=True).fill('## QA persist')
            click('Save changes')
            saved()
            assert studio.docs()==docs and not errors,errors
            print('PASS one Markdown workflow, model inventory, desktop widths, drafts, conflict, task snapshot, reset, unchanged documents')
        except Exception:
            print(errors,a.locator('body').inner_text()[-450:])
            raise
        finally:
            context.close()
            browser.close()

if __name__=='__main__':
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    with tempfile.TemporaryDirectory(dir=ROOT/'.runtime') as folder:
        project=Path(folder)/'Prompts.pcore'
        env=dict(os.environ,PHOTOCORE_PROJECT=str(project),PHOTOCORE_PORT=str(port),
                 PHOTOCORE_CODEX_THREAD='',PHOTOCORE_PANEL_MODE='inbox',PYTHONUTF8='1')
        proc=subprocess.Popen([ROOT/'.venv/Scripts/python.exe','-B','-c','from scripts.prompts_e2e import serve;serve()'],
                              cwd=ROOT,env=env,stdin=subprocess.PIPE,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try:run(Studio(port,thread=''),project)
        finally:
            proc.stdin.close()
            proc.wait(timeout=10)
        subprocess.run([ROOT/'.venv/Scripts/python.exe','-B','-c',
            "from app.prompts import current; assert current()['instructions']=='## QA persist'"],
            cwd=ROOT,env=env,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        print('PASS Markdown reloaded by a new process')
