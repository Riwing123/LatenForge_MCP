"""Exercise agent-authored controls without changing any main-project edits."""
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from photocore import Studio,ROOT
s=Studio(7927)
assert Path(s.request('doctor')['project']).resolve()==ROOT/'.runtime/Qa-RT.pcore'
k=s.docs()[0]['id']
read=lambda:s.get(k)
from scripts.portrait_fixture import plan
d=read()
d=s.edit(k,d['rev'],'reset')
d=s.design(k,d['rev'],plan(s),panel='<WarpEditor />\n## 局部检查\n<CompareView />\n<CropView />\n<MaskEditor />')
assert read()['state'].get('warp') is not None
def commit(title,fn):
    n=read()['rev']
    fn()
    expect(p.locator('.stamp')).to_have_text('已保存 · V'+str(n+1))
    print(title,'PASS',flush=True)
with sync_playwright() as pw:
    b=pw.chromium.launch(channel='chrome',headless=True)
    p=b.new_page(locale='zh-CN',viewport={'width':1440,'height':900})
    p.set_default_timeout(18000)
    errors=[]
    p.on('pageerror',lambda e:errors.append(str(e)))
    p.on('response',lambda r:errors.append([r.status,r.url]) if r.status>=400 else None)
    btn=lambda name:p.get_by_role('button',name=name,exact=True)
    def capture(name):
        p.wait_for_timeout(450)
        p.screenshot(path=str(ROOT/'.runtime'/('design-'+name+'.jpg')),type='jpeg',quality=88)
    def slide(label,n):
        bar=p.get_by_role('slider',name=label,exact=True)
        bar.fill(str(n));bar.press('Tab')
    try:
        p.goto('http://127.0.0.1:7927/?doc='+s.docs()[1]['id'])
        p.locator('.frame img').first.wait_for()
        p.goto('http://127.0.0.1:7927/?doc='+k)
        p.locator('.frame img').first.wait_for()
        btn('采用建议').wait_for()
        capture('initial')
        commit('apply',btn('采用建议').click)
        assert read()['state']['warp']['controls'][0]['value']==.88
        btn('查看布点').click()
        p.locator('.guides').wait_for()
        p.get_by_text('原尺寸采样').wait_for()
        capture('guides')
        btn('隐藏布点').click()
        btn('方案差异').click()
        p.get_by_text('方案差异 ×6').wait_for()
        capture('diff')
        btn('关闭差异').click()
        commit('channel',lambda:slide('画面右侧轮廓',.4))
        p.get_by_label('编辑方案细节').select_option('left')
        commit('individual anchor',lambda:slide('横向偏移',4.5))
        assert read()['state']['warp']['controls'][0]['pulls'][0]['dx']==4.5
        commit('disable',p.get_by_title('停用方案').click)
        assert not read()['state']['warp']['enabled']
        p.get_by_title('计算设备').click()
        p.get_by_text('像素引擎').wait_for()
        capture('compute')
        assert 'OpenCL' in p.locator('.devices').inner_text()
        btn('关闭设备信息').click()
        commit('neutral',btn('归零').click)
        n=read()['rev']
        s.edit(k,n,'ui',mode='append',text='<Slider bind="warp.curve" label="弧线强度" />')
        p.get_by_role('slider',name='弧线强度').wait_for()
        commit('dynamic slider',lambda:slide('弧线强度',.53))
        assert read()['state']['warp']['controls'][2]['value']==.53
        p.reload()
        expect(p.get_by_role('slider',name='弧线强度')).to_have_value('0.53')
        assert not errors,errors
        for w,h in [(768,1024),(390,844)]:
            p.set_viewport_size(dict(width=w,height=h))
            capture(str(w))
            assert p.locator('body').evaluate('(e)=>e.scrollWidth <= window.innerWidth')
        print('PASS agent design and GPU UI',flush=True)
    except:
        print('errors',errors,p.locator('body').inner_text()[-600:])
        capture('error')
        raise
    finally:b.close()
