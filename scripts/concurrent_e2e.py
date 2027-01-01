"""Two Codex panels sharing a browser and an isolated scripts.qaserver on 7927."""
import uuid
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from photocore import ROOT,Studio

qa=ROOT/'.runtime/Qa-RT.pcore'
left,right=(Studio(7927,thread=str(uuid.uuid4())) for _ in range(2))
assert Path(left.request('doctor')['project']).resolve()==qa
a,b=left.docs()[:2]
assert a['id']!=b['id']
errors=[]

def gate(client):return qa/f'hold-{client.thread}'
def url(client,row):return client.get(row['id'],True)['codexPanel']['target']['url']
def thumbnail(page,row):return page.locator('.strip button').filter(has=page.locator(f'img[src^="/api/thumb/{row["id"]}"]'))
def status(page):return page.locator('.editStatus')
def marks(page):return page.locator('.strip .editUnread')
def button(page,name):return page.get_by_role('button',name=name,exact=True)
def ready(page):
    expect(page.get_by_text('已绑定当前对话')).to_be_visible()
    expect(page.locator('.stamp .online')).to_be_attached()
    expect(page.locator('.follow')).to_have_attribute('aria-pressed','true')
    page.locator('.frame img').first.wait_for()

def send(page):
    button(page,'修形').click()
    button(page,'柔和轮廓').click()
    button(page,'发送').click()
    expect(page.locator('.receipt').first).to_have_attribute('data-status','running')

def running(page,row):
    line=status(page)
    expect(line).to_be_visible()
    expect(line).to_contain_text('处理中')
    expect(line).to_contain_text(row['name'])
    expect(thumbnail(page,row).locator('.editPending')).to_be_visible()
    expect(marks(page)).to_have_count(0)

def no_overflow(page):
    assert status(page).evaluate('''el=>{
        const r=el.getBoundingClientRect()
        return r.width>0 && r.left>=0 && r.right<=innerWidth+1 &&
            document.documentElement.scrollWidth<=innerWidth+1
    }''')

def badge(page,row):
    dot=thumbnail(page,row).locator('.editUnread')
    expect(dot).to_be_visible()
    assert dot.evaluate('''el=>{
        const t=el.closest('button').getBoundingClientRect(), d=el.getBoundingClientRect()
        const x=(d.x+d.width/2-t.x)/t.width, y=(d.y+d.height/2-t.y)/t.height
        const [r,g,b]=getComputedStyle(el).backgroundColor.match(/[0-9]+/g).map(Number)
        return d.width<=16 && d.height<=16 && x>=.65 && x<=1 && y>=0 && y<=.35 && b>r && b>g
    }'''), 'Expected a small blue dot in the top-right of the thumbnail'

def seen(page,row):
    with page.expect_response(lambda r:'/api/bridge/seen/' in r.url) as response:
        thumbnail(page,row).click()
    assert response.value.ok
    expect(thumbnail(page,row).locator('.editUnread')).to_have_count(0)

def shot(page,name):
    page.screenshot(path=str(ROOT/'.runtime'/f'concurrent-{name}.png'))

with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='chrome',headless=True)
    ctx=browser.new_context(locale='zh-CN',viewport={'width':1280,'height':840})
    ctx.set_default_timeout(12000)
    def panel(client,row):
        page=ctx.new_page()
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('response',lambda r:errors.append((r.status,r.url)) if r.status>=400 else None)
        page.goto(url(client,row))
        ready(page)
        return page
    try:
        p,q=panel(left,a),panel(right,b)
        # A desktop host can reuse a tab by replacing only its binding fragment.
        button(p,'修形').click()
        button(p,'柔和轮廓').click()
        p.get_by_label('发给 Codex').fill('Private draft')
        p.goto(url(right,a))
        expect(button(p,'柔和轮廓')).to_have_attribute('aria-pressed','false')
        expect(p.get_by_label('发给 Codex')).to_have_value('')
        expect(button(p,'发送')).to_be_disabled()
        p.goto(url(left,a))
        ready(p)
        gate(left).touch(exist_ok=False)
        gate(right).touch(exist_ok=False)
        send(p)
        send(q)
        running(p,a)
        running(q,b)
        expect(status(p)).not_to_contain_text(b['name'])
        expect(status(q)).not_to_contain_text(a['name'])
        # Both jobs must still be running when the user switches photos.
        thumbnail(p,b).click()
        expect(p).to_have_url(url(left,b))
        running(p,a)
        p.set_viewport_size({'width':390,'height':844})
        no_overflow(p)
        shot(p,'running')
        gate(left).unlink()
        badge(p,a)
        expect(status(p)).to_be_hidden()
        expect(p).to_have_url(url(left,b))
        running(q,b)
        shot(p,'done')
        gate(right).unlink()
        badge(q,b)
        expect(status(q)).to_be_hidden()
        for page,client,row in [(p,left,a),(q,right,b)]:
            expect(marks(page)).to_have_count(1)
            assert client.get(row['id'],True)['rev']==row['rev']+1
            page.reload()
            ready(page)
            badge(page,row)
            expect(marks(page)).to_have_count(1)
        seen(p,a)
        badge(q,b)
        seen(q,b)  # Clicking the already open photo also acknowledges its result.
        for page,client in [(p,left),(q,right)]:
            page.reload()
            ready(page)
            expect(marks(page)).to_have_count(0)
            assert not client.request('bridge/overview')['items']
        print('PASS concurrent claims, chat isolation, focus, unread placement and acknowledgement',flush=True)

        # The same chat can submit another photo while its first edit is busy.
        gate(left).touch(exist_ok=False)
        send(p)
        thumbnail(p,b).click()
        expect(p).to_have_url(url(left,b))
        send(p)
        expect(status(p)).to_contain_text('2 张')
        for row in (a,b):expect(status(p)).to_contain_text(row['name'])
        no_overflow(p)
        shot(p,'multiple')
        gate(left).unlink()
        expect(marks(p)).to_have_count(2)
        expect(status(p)).to_be_hidden()
        expect(marks(q)).to_have_count(0)
        seen(p,a)
        badge(p,b)
        seen(p,b)
        # A failed request must never produce a completion mark.
        p.get_by_label('发给 Codex').fill('QA rejected request')
        button(p,'发送').click()
        expect(p.locator('.receipt').first).to_have_attribute('data-status','failed')
        expect(status(p)).to_be_hidden()
        expect(marks(p)).to_have_count(0)
        assert not errors,errors
        print('PASS multiple photos in one chat, narrow panel and failed edit',flush=True)
    except Exception:
        for i,page in enumerate(ctx.pages):
            print(errors,page.locator('body').inner_text()[:500],flush=True)
            shot(page,f'error-{i}')
        raise
    finally:
        for client in (left,right):gate(client).unlink(missing_ok=True)
        browser.close()
