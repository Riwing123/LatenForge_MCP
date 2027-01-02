"""RT interaction checks on a synthetic chart or a supplied RAW fixture."""
import argparse
import hashlib
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright,expect
from scripts.qa_studio import temporary_studio


def measure_drag(page,ev):
    """Count unique animation ticks with a new native frame, excluding CSS changes."""
    page.evaluate("""() => {
        window.frameTimes = []
        const ctx = document.querySelector('.rtRaster').getContext('2d',{alpha:false})
        const draw = ctx.putImageData.bind(ctx)
        ctx.putImageData = (...args) => {
            draw(...args)
            requestAnimationFrame(t => {
                if (window.frameTimes.at(-1) !== t) window.frameTimes.push(t)
            })
        }
    }""")
    box=ev.bounding_box()
    def move(p):
        page.mouse.move(box['x']+box['width']*p,box['y']+box['height']/2)
    move(.5)
    page.mouse.down()
    for i in range(80):
        move(.5+(i+1)*.005)
        page.wait_for_timeout(5)
    frames,edge=page.evaluate("""() => {
        const el=document.querySelector('.rtRaster')
        return [window.frameTimes,Math.max(el.width,el.height)]
    }""")
    page.keyboard.press('Escape')
    page.mouse.up()
    expect(page.locator('.rtRaster')).to_be_hidden(timeout=20000)
    if len(frames)>1:
        print('Exposure drag:',len(frames),'frames at',edge,'px,',
              round(1000*(len(frames)-1)/(frames[-1]-frames[0]),1),'fps')
    else:
        print('Too few exposure frames to measure during drag:',len(frames))


def run(source,measure=False):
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
        expect(page.locator('.stage .frame > img').first).to_be_visible()
        if measure and worker:
            for _ in range(300):
                if s.request('doctor')['develop']['preview']['frames']:break
                page.wait_for_timeout(100)
            measure_drag(page,ev)
            assert s.get(doc)['rev']==d['rev']
        page.evaluate("""() => {
            window.disabledDuringDrag = false
            window.instantPreview = false
            const photo = document.querySelector('.stage .frame > img')
            new MutationObserver(() => {
                if (photo.style.filter.includes('brightness(')) window.instantPreview = true
            }).observe(photo,{attributes:true,attributeFilter:['style']})
            const field = document.querySelector('aside fieldset')
            new MutationObserver(() => {window.disabledDuringDrag = true})
              .observe(field,{attributes:true,attributeFilter:['disabled']})
        }""")
        box=ev.bounding_box()
        def frame(r):return '/api/view/' in r.url and r.request.post_data_json.get('draft')
        page.mouse.move(box['x']+box['width']*.5,box['y']+box['height']*.5)
        from contextlib import nullcontext
        with (page.expect_response(frame) if worker else nullcontext()) as preview:
            page.mouse.down()
            page.mouse.move(box['x']+box['width']*.58,box['y']+box['height']*.5,steps=12)
        if worker:
            live=preview.value
            assert live.ok and live.headers['x-render-quality']=='draft'
            assert live.headers['content-type']=='application/octet-stream'
            w,h=map(int,live.headers['x-size'].split('x'))
            assert len(live.body())==w*h*4
            expect(page.locator('.rtRaster')).to_be_visible()
            with page.expect_response(lambda r:frame(r) and r.request.post_data_json['edge']>max(w,h)):
                # Stop moving for inspection without releasing the pointer.
                page.mouse.move(box['x']+box['width']*.59,box['y']+box['height']*.5)
        assert page.evaluate('window.instantPreview')
        assert s.get(doc)['rev']==d['rev']
        with page.expect_response(lambda r:'/api/change/' in r.url) as commit:
            page.mouse.up()
        manual=commit.value.json()
        assert manual['rev']==d['rev']+1 and manual['state']['develop']['exposure']>0
        assert manual['state']['rt']['pending'] and ev.is_enabled()
        # A second release must be accepted before the first render is done.
        contrast=slider('对比度')
        box=contrast.bounding_box()
        premature=[]
        def observe(r):
            if '/api/change/' in r.url:premature.append(r)
        page.on('request',observe)
        page.mouse.move(box['x']+box['width']*.55,box['y']+box['height']*.5)
        page.mouse.down()
        page.mouse.move(box['x']+box['width']*.70,box['y']+box['height']*.5,steps=15)
        page.wait_for_timeout(100)
        page.remove_listener('request',observe)
        assert not premature and float(contrast.input_value())>25
        with page.expect_response(lambda r:'/api/change/' in r.url) as more:
            page.mouse.up()
        assert more.value.request.post_data_json['title']=='对比度'
        second=more.value.json()
        assert second['rev']==manual['rev']+1 and second['state']['rt']['pending']
        assert second['state']['develop']['exposure']==manual['state']['develop']['exposure']
        assert second['state']['develop']['contrast']>manual['state']['develop']['contrast']
        assert not page.evaluate('window.disabledDuringDrag')
        # SDK reads must wait for formal pixels even immediately after a release.
        ready=s.get(doc)
        assert ready['head']==second['head'] and ready['state']['rt']['wide']
        assert not ready['state']['rt'].get('pending')
        expect(page.locator('.stage .frame > img').first).to_have_css('filter','none')
        expect(page.locator('.rtRaster')).to_be_hidden(timeout=20000)
        agent=s.edit(doc,second['rev'],patch={'develop':{'exposure':.65,'temperature':5800},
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
        page.close()
        browser.close()
        assert not errors,errors
        print('PASS',d['meta']['w'],d['meta']['h'],'draft',worker,'two nonblocking gestures, SDK, smart panel, source unchanged')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path,nargs='?')
    parser.add_argument('--measure',action='store_true',help='Measure warmed-up exposure canvas frames')
    args=parser.parse_args()
    run(args.source,args.measure)
