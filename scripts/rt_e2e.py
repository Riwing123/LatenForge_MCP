"""RT interaction checks on a synthetic chart or a supplied RAW fixture."""
import argparse
import hashlib
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright,expect
from scripts.qa_studio import temporary_studio


def run(source):
    with temporary_studio() as (root,s),sync_playwright() as pw:
        if source is None:
            source=root/'gradient.png'
            Image.linear_gradient('L').convert('RGB').resize((1280,800)).save(source)
        sha=hashlib.sha256(source.read_bytes()).digest()
        d=s.link(source)
        doc=d['meta']['id']
        worker=s.request('doctor')['develop']['preview']['installed']
        browser=pw.chromium.launch(channel='msedge',headless=True)
        page=browser.new_page(locale='zh-CN',viewport=dict(width=1440,height=960))
        page.set_default_timeout(60000)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('response',lambda r:errors.append(str(r.status)+' '+r.url) if r.status>=400 else None)
        page.goto(f'http://127.0.0.1:{s.port}/?doc={doc}')
        def button(name):return page.get_by_role('button',name=name,exact=True)
        def slider(name):return page.get_by_role('slider',name=name,exact=True)
        if d['meta']['raw']:
            button('暗房').click()
            for name in ('standard','neutral','unclipped'):
                with page.expect_response(lambda r:'/api/view/' in r.url and
                        r.request.post_data_json.get('source')==name) as ref:
                    page.get_by_label('查看参考').select_option(name)
                assert ref.value.ok and ref.value.headers['x-render-quality']=='final'
                assert s.get(doc)['rev']==d['rev']
        button('调色').click()
        ev=slider('曝光')
        ev.scroll_into_view_if_needed()
        box=ev.bounding_box()
        def frame(r):return '/api/view/' in r.url and r.request.post_data_json.get('draft')
        page.mouse.move(box['x']+box['width']*.5,box['y']+box['height']*.5)
        from contextlib import nullcontext
        with (page.expect_response(frame) if worker else nullcontext()) as preview:
            page.mouse.down()
            page.mouse.move(box['x']+box['width']*.58,box['y']+box['height']*.5,steps=12)
        if worker:assert preview.value.ok and preview.value.headers['x-render-quality']=='draft'
        assert s.get(doc)['rev']==d['rev']
        with page.expect_response(lambda r:'/api/change/' in r.url) as commit:
            page.mouse.up()
        manual=commit.value.json()
        assert manual['rev']==d['rev']+1 and manual['state']['develop']['exposure']>0
        agent=s.edit(doc,manual['rev'],patch={'develop':{'exposure':.65,'temperature':5800},
            'panel':'<Slider bind="develop.exposure" label="共享曝光" />'})
        expect(ev).to_have_value('0.65',timeout=10000)
        expect(slider('色温')).to_have_value('5800')
        button('智能面板').click()
        expect(slider('共享曝光')).to_have_value('0.65')
        with page.expect_response(lambda r:'/api/change/' in r.url) as receipt:
            slider('共享曝光').press('ArrowRight')
        assert receipt.value.json()['rev']==agent['rev']+1
        assert abs(s.develop(doc)['settings']['exposure']-.7)<.001
        assert hashlib.sha256(source.read_bytes()).digest()==sha
        browser.close()
        assert not errors,errors
        print('PASS',d['meta']['w'],d['meta']['h'],'draft',worker,'one commit, SDK, smart panel, source unchanged')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path,nargs='?')
    run(parser.parse_args().source)
