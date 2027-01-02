"""Exercise portrait drafts, delivery and live tuning on a synthetic chart."""
from PIL import Image
from playwright.sync_api import expect, sync_playwright
from app.portrait import FEATURES, guidance
from photocore import ROOT
from scripts.qa_studio import temporary_studio

assets = ''.join(p.read_text(encoding='utf-8') for p in (ROOT / 'web/dist-rt/assets').glob('*.js'))
assert assets and 'portraitGuide' not in assets
assert not any(f[k] in assets for f in FEATURES.values() for k in ('goal','measure','strategy','protect','when'))
assert not any(f['technical'][k] in assets for f in FEATURES.values()
               for k in ('locate', 'scope', 'direction', 'strength', 'lock', 'check'))
assert not any(f['calibration']['measure'] in assets for f in FEATURES.values())

with temporary_studio() as (root,s), sync_playwright() as pw:
    source = root / 'gradient.png'
    # Keep the fitted chart below the native-resolution tile threshold.
    Image.linear_gradient('L').convert('RGB').resize((2400,1600)).save(source)
    doc = s.link(source)['meta']['id']
    before = s.get(doc)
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
    notice = page.locator('.portraitNotice')

    def option(name):
        return picker.get_by_role('button', name=name, exact=True)

    def choose(name):
        option(name).click()
        expect(option(name)).to_have_attribute('aria-pressed', 'true')

    def check_notice(name):
        expect(notice).to_have_count(1)
        expect(notice).to_be_in_viewport()
        expect(notice).to_have_attribute('role', 'status')
        expect(notice).to_contain_text(name)
        expect(notice).to_contain_text('排队')

    def shot(name):
        aside.evaluate('e => e.scrollTop = 0')
        aside.screenshot(path=str(ROOT / '.runtime' / f'portrait-{name}.png'))

    def fits():
        assert aside.evaluate('e => e.scrollWidth <= e.clientWidth + 1')
        assert page.locator('body').evaluate('e => e.scrollWidth <= innerWidth + 1')

    def check_art():
        # Visit every subpage. A missing drawing or a clipped path is easy to
        # miss when checking just the initial row of each category.
        visited = []
        for tab in picker.locator('.portraitTabs button').all():
            tab.click()
            pages = picker.locator('.portraitPages button').all()
            for section in pages or [None]:
                if section:
                    section.click()
                fits()
                ids = picker.locator('[data-feature]').evaluate_all('els => els.map(e=>e.dataset.feature)')
                labels = picker.locator('[data-feature]').evaluate_all("""els => els.map(e =>
                    (e.matches('button') ? e : e.querySelector('input')).getAttribute('aria-label'))""")
                assert [FEATURES[i]['label'] for i in ids] == labels
                visited.extend(ids)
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
        assert len(visited) == len(set(visited)) == 148 and set(visited) == set(FEATURES)

    def deliver(labels, receipt, operation=None):
        count = len(submissions)
        with page.expect_response('**/api/bridge/submit') as submitted:
            send.click()
        expect(notice).to_be_hidden(timeout=1200)
        event = submitted.value.json()
        assert len(submissions) == count + 1
        assert event['doc'] == doc and event['rev'] == before['rev']
        assert sorted(i['label'] for i in event['portrait']) == sorted(labels)
        claimed = s.next_event(key=event['id'])
        assert claimed['doc'] == doc and claimed['portrait'] == event['portrait']
        assert 'photoGuidance' not in event
        guide = claimed['photoGuidance']['portraitGuide']
        assert guide['source'] == 'enqueue' and guide == guidance(event['portrait']) and not guide['unmatched']
        assert guide['version'] == 4 and guide['geometry']['calibration']
        assert all(f['at100'] == f['calibration']['at100'] for f in guide['features'].values())
        assert all(f['technical']['mediapipe'] for f in guide['features'].values())
        assert all(s['q'] is not None for s in guide['selections'])
        assert len(guide['selections']) == len(labels)
        if operation:
            s.apply_event(claimed, operation, receipt)
        else:
            s.finish(claimed, receipt)
        expect(aside.locator('.receipt').first).to_contain_text(receipt)
        expect(send).to_be_disabled()
        after = s.get(doc)
        if operation:
            assert after['rev'] == before['rev'] + 1
            return after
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
        expect(notice).to_be_hidden()
        expect(picker.get_by_text('特征说明')).to_have_count(0)
        expect(send).to_be_disabled()
        choose('美肤')
        choose('肤色')
        even = picker.get_by_role('slider', name='肤色统一', exact=True)
        even.fill('45')
        choose('暖白')
        expect(even).to_have_value('45')
        expect(picker.get_by_role('slider', name='肤色统一 · 强度', exact=True)).to_have_count(0)
        choose('原图')
        expect(even).to_have_value('45')
        even.fill('0')
        expect(send).to_be_disabled()
        choose('修脸')
        choose('经典')
        check_notice('经典')
        notice.get_by_role('button').click()
        expect(notice).to_be_hidden(timeout=1000)
        expect(option('经典')).to_have_attribute('aria-pressed', 'true')
        picker.get_by_role('slider', name='经典 · 强度', exact=True).fill('48')
        expect(notice).to_be_hidden()
        expect(send).to_be_enabled()
        choose('幼态')
        check_notice('幼态')
        option('幼态').click()
        expect(notice).to_be_hidden(timeout=1000)
        expect(send).to_be_disabled()
        choose('经典')
        check_notice('经典')
        page.keyboard.press('Escape')
        expect(notice).to_be_hidden(timeout=1000)
        expect(option('经典')).to_have_attribute('aria-pressed', 'true')
        expect(send).to_be_enabled()
        choose('美体')
        expect(send).to_be_disabled()
        page.set_viewport_size({'width':462,'height':590})
        shot('compact')
        fits()
        expect(option('经典')).to_be_in_viewport()
        choose('自然')
        check_notice('自然')
        fits()
        page.set_viewport_size({'width':1440,'height':980})
        for name in ('经典', '自然', '纤细', '沙漏', '体态管理', '增肌塑形', '减脂瘦身'):
            expect(option(name).locator('.portraitGlyph')).to_be_visible()
        choose('沙漏')
        check_notice('沙漏')
        expect(notice).not_to_contain_text('自然')
        expect(option('自然')).to_have_attribute('aria-pressed', 'false')
        shot('body')
        choose('原图')
        expect(notice).to_be_hidden(timeout=1000)
        expect(send).to_be_disabled()
        choose('比例')
        choose('腰臀比')
        choose('嘴型')
        expect(send).to_be_disabled()
        choose('花瓣唇')
        choose('美肤')
        choose('肤质')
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

        # Draft controls stay in the reshaping tool, including independent sides.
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
        check_notice('小翘鼻')
        notice.get_by_role('button').click()
        expect(notice).to_be_hidden(timeout=1000)
        picker.get_by_role('slider',name='小翘鼻 · 强度',exact=True).fill('62')
        expect(notice).to_be_hidden()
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
        assert len(submissions) == 2

        # Deliver a real warp through the same request the user sent. Keep the
        # test displacement centred and proportional to either QA photo.
        choose('脸型')
        choose('柔和轮廓')
        check_notice('柔和轮廓')
        w, h = before['meta']['w'], before['meta']['h']
        anchor = dict(x=w/2, y=h/2, r=min(w, h)/6)
        plan = dict(title='QA · 轮廓', controls=[
            dict(id='curve', label='下巴弧线', value=.25, min=-1, max=1.5, step=.05,
                 pulls=[dict(**anchor, dx=anchor['r']/6)]),
            dict(id='jaw', label='下颌', value=0, pulls=[dict(**anchor, dy=anchor['r']/8)])])
        curve = '<Portrait category="face" section="脸型" label="柔和轮廓" bind="warp.curve" />'
        jaw = '<Portrait category="face" section="脸型" label="收拢下颌" bind="warp.jaw" />'
        panel = deliver(['柔和轮廓'], 'QA · 轮廓方案', dict(op='design', plan=plan, panel=curve))
        rev = panel['rev']
        changes = []
        page.on('request', lambda r: changes.append(r.post_data_json) if r.url.endswith('/change/'+doc) else None)
        # Only an explicit click on a completed result should change tools.
        expect(page.locator('.strip .picked .editUnread')).to_be_visible()
        expect(picker).to_be_visible()
        page.locator('.strip .picked').click()
        expect(aside.get_by_role('button', name='智能', exact=True)).to_have_class('selected')
        expect(page.locator('.strip .picked .editUnread')).to_be_hidden()
        details = aside.locator('.portraitDetail')
        bar = details.get_by_role('slider', name='柔和轮廓', exact=True)

        def check_tuning():
            expect(picker).to_have_count(0)
            expect(notice).to_be_hidden()
            expect(send).to_be_disabled()
            assert len(submissions) == 3

        expect(details).to_have_count(1)
        expect(details.locator('.portraitGlyph')).to_be_visible()
        expect(bar).to_have_value('0.25')
        for key, value in [('min', '-1'), ('max', '1.5'), ('step', '0.05')]:
            expect(bar).to_have_attribute(key, value)
        check_tuning()
        panel = s.edit(doc, rev, 'ui', mode='append', text=jaw, panelRev=panel['panelRev'])
        expect(details).to_have_count(2)
        panel = s.edit(doc, rev, 'ui', mode='patch', old=curve,
                       text='## 轮廓微调\n' + curve, panelRev=panel['panelRev'])
        expect(aside.get_by_role('heading', name='轮廓微调')).to_be_visible()
        expect(details.get_by_role('slider', name='收拢下颌', exact=True)).to_have_value('0')
        check_tuning()
        shot('stream')

        # Compare pixels from two draft frames of equal size. Comparing a
        # draft to a saved frame would also detect a change in resolution.
        image = page.locator('.frame img').first
        raster = page.locator('.frame .rtRaster')
        expect(image).to_be_visible()
        expect(page.locator('.frameStatus')).to_be_hidden()
        bar.scroll_into_view_if_needed()
        box = bar.bounding_box()
        x, y = box['x'], box['y'] + box['height']/2

        def preview(action):
            # While dragging, the current renderer paints RGBA frames on the
            # canvas. Wait for the larger, settled frame before sampling it.
            with page.expect_response(lambda r: r.url.endswith('/view/'+doc) and
                                      r.request.post_data_json.get('draft') and r.request.post_data_json['edge'] >= 640 and
                                      'warp' in r.request.post_data_json.get('patch', {})) as response:
                action()
            assert response.value.ok and response.value.headers['x-render-quality'] == 'draft'
            w,h = response.value.headers['x-size'].split('x')
            expect(raster).to_be_visible()
            expect(raster).to_have_attribute('width', w)
            expect(raster).to_have_attribute('height', h)
            expect(page.locator('.frameStatus')).to_be_hidden()
            check_tuning()
            return raster.evaluate("""img => {
                const c = document.createElement('canvas')
                c.width = c.height = 96
                c.getContext('2d').drawImage(img, img.width/2-48, img.height/2-48, 96, 96, 0, 0, 96, 96)
                return [img.width, img.height, c.toDataURL()]
            }""")

        page.mouse.move(x + box['width']*.1, y)
        first = preview(page.mouse.down)
        second = preview(lambda: page.mouse.move(x + box['width']*.9, y))
        assert first[:2] == second[:2] and first[2] != second[2]
        page.wait_for_timeout(700)  # Stay pressed beyond the normal autosave delay.
        assert not changes and s.get(doc)['rev'] == rev
        value = float(bar.input_value())
        assert value > .25
        with page.expect_response('**/api/change/'+doc):
            page.mouse.up()
        expect(page.locator('.stamp')).to_have_text(f'已保存 · V{rev+1}')
        saved = s.get(doc)
        assert saved['rev'] == rev + 1
        assert [c['value'] for c in saved['state']['warp']['controls']] == [value, 0]
        assert s.request('history/'+doc)[0]['author'] == 'user'
        check_tuning()
        page.get_by_title('撤销 (Ctrl Z)').click()
        expect(bar).to_have_value('0.25')
        expect(page.locator('.frameStatus')).to_be_hidden()
        page.mouse.move(x + box['width']*.1, y)
        preview(page.mouse.down)
        page.keyboard.press('Escape')
        page.mouse.move(x + box['width']*.35, y)
        page.mouse.up()
        expect(bar).to_have_value('0.25')
        assert s.get(doc)['head'] == panel['head']
        assert [c['op'] for c in changes] == ['edit', 'undo']

        # A legacy unbound block still edits this plan, without a draft picker.
        s.edit(doc, rev+2, 'ui', mode='replace', text='<Portrait />', panelRev=panel['panelRev'])
        expect(aside.locator('.design')).to_have_count(1)
        expect(aside.get_by_role('slider', name='下巴弧线', exact=True)).to_have_value('0.25')
        check_tuning()
        assert not errors, errors
        print('PASS streamed tuning, live pixels, single user commit, undo and legacy layout')
    except Exception:
        print(errors, aside.inner_text()[:600])
        shot('error')
        raise
    finally:
        browser.close()
        current = s.get(doc)
        if current['head'] != before['head']:
            restored = s.edit(doc, current['rev'], 'goto', target=before['head'])
            s.panel(restored, before['scenes'], text=before['panelText'])
