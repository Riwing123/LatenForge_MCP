"""Exercise portrait drafts and delivery on scripts.qaserver without invoking a model."""
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
from photocore import ROOT, Studio

s = Studio(7927, thread='')
if Path(s.request('doctor')['project']).resolve() != ROOT / '.runtime/Qa.pcore':
    raise RuntimeError('Portrait QA requires the isolated test studio')
doc = s.docs()[0]['id']
before = s.get(doc)

with sync_playwright() as pw:
    browser = pw.chromium.launch(channel='chrome', headless=True)
    page = browser.new_page(locale='zh-CN', viewport={'width': 1440, 'height': 980})
    page.set_default_timeout(12000)
    errors, submissions = [], []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.on('response', lambda r: errors.append((r.url, r.status)) if r.status >= 400 else None)
    page.on('request', lambda r: submissions.append(r.url) if r.url.endswith('/bridge/submit') else None)
    aside = page.locator('aside')
    picker = aside.locator('.portraitPicker')
    send = aside.get_by_role('button', name='发送', exact=True)

    def option(name):
        return picker.get_by_role('button', name=name, exact=True)

    def choose(name):
        option(name).click()
        expect(option(name)).to_have_attribute('aria-pressed', 'true')

    def shot(name):
        aside.evaluate('e => e.scrollTop = 0')
        aside.screenshot(path=str(ROOT / '.runtime' / f'portrait-{name}.png'))

    def fits():
        assert aside.evaluate('e => e.scrollWidth <= e.clientWidth + 1')
        assert page.locator('body').evaluate('e => e.scrollWidth <= innerWidth + 1')

    def check_art():
        # Visit every subpage. A missing drawing or a clipped path is easy to
        # miss when checking just the initial row of each category.
        for tab in picker.locator('.portraitTabs button').all():
            tab.click()
            pages = picker.locator('.portraitPages button').all()
            for section in pages or [None]:
                if section:
                    section.click()
                fits()
                icons = picker.locator('.portraitGlyph')
                if tab.inner_text() != '美肤':
                    expect(picker.locator('.portraitCard:not([aria-label="原图"]) .portraitGlyph')).to_have_count(
                        picker.locator('.portraitCard:not([aria-label="原图"])').count())
                expect(picker.locator('.portraitDetail .portraitGlyph')).to_have_count(picker.locator('.portraitDetail').count())
                assert icons.evaluate_all("""async icons => {
                  await Promise.all(icons.filter(icon=>icon.tagName==='IMG').map(icon=>icon.decode()))
                  return icons.every(icon => {
                    if (icon.tagName==='IMG') return icon.naturalWidth>0 && icon.naturalHeight>0
                    const b = icon.getBBox(), box = icon.viewBox.baseVal
                    return b.width > 0 && b.height > 0 && b.x >= 0 && b.y >= 0 &&
                        b.x+b.width <= box.width && b.y+b.height <= box.height
                  })
                }""")
            if pages:
                pages[0].click()
        choose('修脸')

    def deliver(labels, receipt):
        count = len(submissions)
        with page.expect_response('**/api/bridge/submit') as submitted:
            send.click()
        event = submitted.value.json()
        assert len(submissions) == count + 1
        assert event['doc'] == doc and event['rev'] == before['rev']
        assert sorted(i['label'] for i in event['portrait']) == sorted(labels)
        claimed = s.next_event(key=event['id'])
        assert claimed['doc'] == doc and claimed['portrait'] == event['portrait']
        s.finish(claimed, receipt)
        expect(aside.locator('.receipt').first).to_contain_text(receipt)
        expect(send).to_be_disabled()
        after = s.get(doc)
        assert (after['head'], after['rev']) == (before['head'], before['rev'])
        return event

    try:
        page.goto(s.url[:-4] + '?doc=' + doc)
        expect(page.get_by_text('未绑定对话 · 仅排队')).to_be_visible()
        page.get_by_role('button', name='修形', exact=True).click()
        expect(option('修脸')).to_have_attribute('aria-pressed', 'true')
        expect(option('经典').locator('.portraitGlyph')).to_be_visible()
        expect(option('柔和轮廓')).to_be_visible()
        shot('face')
        check_art()
        choose('经典')
        expect(send).to_be_enabled()
        choose('美体')
        expect(send).to_be_disabled()
        page.set_viewport_size({'width':462,'height':590})
        shot('compact')
        fits()
        expect(option('经典')).to_be_in_viewport()
        page.set_viewport_size({'width':1440,'height':980})
        for name in ('经典', '自然', '纤细', '沙漏', '体态管理', '增肌塑形', '减脂瘦身'):
            expect(option(name).locator('.portraitGlyph')).to_be_visible()
        choose('自然')
        choose('沙漏')
        expect(option('自然')).to_have_attribute('aria-pressed', 'false')
        shot('body')
        choose('原图')
        expect(send).to_be_disabled()
        choose('比例')
        choose('腰臀比')
        choose('嘴型')
        expect(send).to_be_disabled()
        choose('花瓣唇')
        choose('美肤')
        photo = option('水光肌').locator('.skinPhoto')
        expect(photo).to_be_visible()
        # Loading the sprite explicitly also catches broken production asset URLs.
        photo.evaluate("""async el => {
            const image = new Image()
            image.src = getComputedStyle(el).backgroundImage.split('"')[1]
            await image.decode()
        }""")
        choose('水光肌')
        shot('skin')
        for width in (390, 768, 1280):
            page.set_viewport_size({'width': width, 'height': 900})
            fits()
        choose('祛瑕')
        slider = picker.get_by_role('slider', name='祛黑眼圈', exact=True)
        slider.fill('47')
        slider.press('Tab')
        assert not submissions
        assert s.get(doc)['rev'] == before['rev']
        event = deliver(['花瓣唇', '水光肌', '祛黑眼圈'], 'QA · portrait received')
        assert next(i for i in event['portrait'] if i['label'] == '祛黑眼圈')['value'] == 47
        print('PASS portrait previews, draft switching, combined request, claim without local edits')

        # Publish complete blocks while the user is composing one request.
        mouth = '<Portrait category="mouth" />'
        skin = '<Portrait category="skin" section="肤色" />'
        panel = s.edit(doc, before['rev'], 'ui', mode='replace', text=mouth)
        page.get_by_role('button', name='调色', exact=True).click()
        aside.get_by_role('button', name='智能', exact=True).click()
        choose('嘟嘟唇')
        panel = s.edit(doc, before['rev'], 'ui', mode='append', text=skin, panelRev=panel['panelRev'])
        choose('暖白')
        panel = s.edit(doc, before['rev'], 'ui', mode='patch', old=mouth,
                       text='## 唇形与肤色\n' + mouth, panelRev=panel['panelRev'])
        expect(aside.get_by_role('heading', name='唇形与肤色')).to_be_visible()
        for label in ('嘟嘟唇', '暖白'):
            expect(option(label)).to_have_attribute('aria-pressed', 'true')
        assert panel['panelRev'] == before['panelRev'] + 3
        assert len(submissions) == 1
        shot('stream')
        deliver(['嘟嘟唇', '暖白'], 'QA · streamed portrait received')
        full=s.edit(doc,before['rev'],'ui',mode='replace',text='<Portrait />',panelRev=panel['panelRev'])
        choose('修脸')
        choose('眼睛')
        size=picker.get_by_role('slider',name='大小',exact=True)
        choose('画面左')
        size.fill('-15')
        choose('画面右')
        size.fill('25')
        expect(aside.locator('.portraitSummary button')).to_have_count(2)
        shot('eyes')
        for width in (390,740,920,1280):
            page.set_viewport_size({'width':width,'height':900})
            fits()
        choose('鼻子')
        choose('小翘鼻')
        picker.get_by_role('slider',name='小翘鼻 · 强度',exact=True).fill('62')
        choose('眉毛')
        choose('柳叶眉')
        choose('眼睛')
        expect(size).to_have_value('25')
        choose('画面左')
        expect(size).to_have_value('-15')
        shot('details')
        detail=deliver(['大小','大小','小翘鼻','柳叶眉'],'QA · image sides')
        assert {(c['side'],c['value'],c['direction']) for c in detail['portrait'] if c['label']=='大小'}=={
            ('left',-15,'缩小'),('right',25,'放大')}
        assert next(c for c in detail['portrait'] if c['label']=='小翘鼻')['value']==62
        s.panel(full, before['scenes'], text=before['panelText'])
        assert not errors, errors
        print('PASS streamed portrait blocks, selections across append and patch, grouped delivery')
    except Exception:
        print(errors, aside.inner_text()[:600])
        shot('error')
        raise
    finally:
        browser.close()
