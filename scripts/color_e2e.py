"""Headless desktop regression in a fresh studio. Only synthetic RGB charts."""
import hashlib
import os
import subprocess
from pathlib import Path

import numpy as np
from io import BytesIO
from PIL import Image
from playwright.sync_api import sync_playwright, expect

from app import icc
from photocore import ROOT
from scripts.qa_studio import temporary_studio


def run():
    with temporary_studio() as (root,client),sync_playwright() as pw:
        path=root/'RGB · chart.png'
        y,x=np.mgrid[0:768,0:1152]
        chart=np.stack([x/1151,y/767,.5+.5*np.cos(x/96)],axis=-1)
        chart[640:]=np.round(x[640:,:,None]/1151*15)/15
        Image.fromarray(np.uint8(np.rint(chart*255))).save(path,icc_profile=icc.builtin('display-p3'))
        original=hashlib.sha256(path.read_bytes()).digest()
        d=client.link(path)
        doc=d['meta']['id']
        assert d['color']['engine']=='RawTherapee' and d['color']['wide']
        assert client.profiles()['profiles'][1]['id']=='display-p3'
        assert client.color(doc,space='srgb')['counts']['outOfGamut']>0
        browser=pw.chromium.launch(channel='msedge',headless=True)
        page=browser.new_page(locale='zh-CN',viewport=dict(width=1387,height=974))
        page.set_default_timeout(15000)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('response',lambda r:errors.append(str(r.status)+' '+r.url) if r.status>=400 else None)
        def shot(key):
            page.wait_for_timeout(230)
            page.screenshot(path=ROOT/'.runtime'/('qa-color-'+key+'.png'))
            for item in page.locator('.cmViews button:visible,.cmSpectrum .slider span:visible').all():
                assert item.evaluate('el=>el.scrollWidth<=el.clientWidth+1'),(key,item.inner_text())
            for selector in ('aside','.cmPanel','.cmTarget','.cmTools','.cmJump','.exFields'):
                for loc in page.locator(selector).all():
                    assert loc.evaluate('el=>el.scrollWidth<=el.clientWidth+1'),(key,selector)
        button=lambda name:page.get_by_role('button',name=name,exact=True)
        label=lambda name:page.get_by_label(name,exact=True)
        def change(fn):
            with page.expect_response(lambda r:'/api/change/' in r.url) as reply:
                fn()
            d=reply.value.json()
            assert 'state' in d,d
            expect(page.locator('aside fieldset')).to_be_enabled()
            return d['state']
        page.goto(f'http://127.0.0.1:{client.port}/?doc={doc}')
        button('调色').click()
        expect(page.get_by_text('RawTherapee 5.13',exact=True)).to_be_visible()
        shot('basic')
        # Assigning an input profile must precede development.
        button('色彩校样').click()
        page.locator('.cmAssign summary').click()
        label('源配置').select_option('srgb')
        state=change(lambda:button('指定输入配置').click())
        assert state['inputICC']['space']=='srgb'
        page.locator('.cmAssign summary').click()
        label('源配置').select_option('original')
        state=change(lambda:button('恢复导入颜色').click())
        assert state['inputICC'] is None
        button('色彩校样').click()
        assert change(lambda:label('曝光').press('ArrowRight'))['develop']['exposure']==.05
        assert change(lambda:page.get_by_role('slider',name='自然饱和度',exact=True).press('ArrowRight'))['develop']['vibrance']==1
        assert client.develop(doc,full=True)['settings']['exposure']==.05
        button('色彩校样').click()
        expect(page.locator('.cmGraph polygon')).to_have_count(3)
        with page.expect_response(lambda r: '/api/view/' in r.url and (r.request.post_data_json or {}).get('canvas')=='display-p3') as preview:
            label('画布显示').select_option('display-p3')
        with Image.open(BytesIO(preview.value.body())) as im:
            assert im.info['icc_profile']==icc.builtin('display-p3')
        button('颜色取样').click()
        box=page.locator('.stage .frame').first.bounding_box()
        with page.expect_response(lambda r:'/sample' in r.url and '/api/color/' in r.url) as measured:
            page.mouse.click(box['x']+.45*box['width'],box['y']+.92*box['height'])
        values=measured.value.json()
        assert values['pixels']==25 and values['model']=='RGB'
        shot('sample')
        button('清除取样').click()
        label('目标空间').select_option('adobe-rgb')
        label('转换意图').select_option('relative')
        button('色域').click()
        expect(page.locator('.cmCanvasTag')).to_contain_text('Adobe RGB')
        expect(page.locator('.cmGraph polygon')).to_have_count(3)
        button('全图分析').click()
        expect(button('返回采样')).to_be_visible()
        shot('gamut')
        # Compare each warning with its own unmarked image, not the import.
        button('对比标记').click()
        expect(page.locator('.cmBefore')).to_have_text('当前成片')
        split=page.get_by_role('slider',name='对比分界线')
        expect(split).to_have_attribute('aria-valuenow','50')
        split.press('ArrowLeft')
        expect(split).to_have_attribute('aria-valuenow','48')
        button('对比标记').click()
        expect(split).to_have_count(0)
        button('裁切').click()
        expect(page.locator('.cmCanvasTag')).to_contain_text('16 bit')
        label('模拟 8 位量化（压缩前）').check()
        expect(page.locator('.cmCanvasTag')).to_contain_text('8 bit')
        with page.expect_response(lambda r:'/api/view/' in r.url and (r.request.post_data_json or {}).get('dither')) as quantized:
            label('抖动减轻色带').check()
        assert quantized.value.ok
        button('对比标记').click()
        expect(page.locator('.cmBefore')).to_have_text('无标记校样')
        button('校样').click()
        expect(page.locator('.cmBefore')).to_have_text('当前成片')
        expect(page.locator('.cmPaired')).to_contain_text('软校样')
        shot('proof-comparison')
        button('对比校样').click()
        expect(split).to_have_count(0)
        expect(page.locator('.cmCanvasTag')).to_contain_text('软校样')
        with page.expect_response(lambda r:'/api/view/' in r.url and
                r.request.post_data_json.get('source')=='current' and
                r.request.post_data_json.get('format')=='png' and
                r.request.post_data_json.get('canvas')=='display-p3') as unmarked:
            button('对比校样').click()
        assert unmarked.value.ok
        expect(page.locator('.cmBefore')).to_have_text('当前成片')
        split.press('End')
        expect(split).to_have_attribute('aria-valuenow','99')
        split.press('Home')
        expect(split).to_have_attribute('aria-valuenow','1')
        button('颜色取样').click()
        expect(split).to_have_count(0)
        button('颜色取样').click()
        profile=root/'Local.icm'
        p=icc.builtin('display-p3').replace('Display P3'.encode('utf-16be'),'Test RGB A'.encode('utf-16be'))
        profile.write_bytes(p)
        page.locator('.cmTarget input[type=file]').set_input_files(profile)
        expect(page.locator('.cmTarget select').first).to_have_value('icc-'+hashlib.sha256(p).hexdigest())
        label('目标空间').select_option('prophoto-rgb')
        button('色彩校样').click()
        expect(page.locator('.cmCanvasTag')).to_have_count(0)
        page.get_by_text('明度曲线',exact=True).click()
        s=change(lambda:page.locator('.cmCurve').click(position=dict(x=81,y=89)))
        assert len(s['develop']['curve'])==7
        s=change(lambda:button('重置曲线').click())
        assert s['develop']['curve']==[0]
        page.get_by_text('明度曲线',exact=True).click()
        page.get_by_text('HSV 混色器',exact=True).click()
        button('蓝').click()
        hsv=page.locator('[data-group=hsv]')
        s=change(lambda:hsv.get_by_role('slider',name='色相',exact=True).press('ArrowRight'))
        assert s['develop']['hsvEnabled'] and abs(s['develop']['hueCurve'][18]-.505)<.00001
        shot('hsv')
        page.get_by_text('细节与降噪',exact=True).click()
        s=change(lambda:label('锐化量').press('ArrowRight'))
        assert s['develop']['sharpen']
        shot('detail')
        page.reload()
        button('调色').click()
        expect(page.get_by_role('slider',name='自然饱和度',exact=True)).to_have_value('1')
        button('色彩校样').click()
        label('目标空间').select_option('prophoto-rgb')
        expect(page.locator('.cmTarget select').first.locator('option')).to_have_count(6)
        expect(label('画布显示')).to_have_value('display-p3')
        label('画布显示').select_option('srgb')
        button('导出').click()
        dialog=page.locator('.exportBox')
        submit=dialog.locator('button[type=submit]')
        dialog.get_by_role('button',name='TIFF',exact=True).click()
        dialog.get_by_role('button',name='沿用校样设置').click()
        expect(dialog.get_by_label('目标空间')).to_have_value('prophoto-rgb')
        expect(submit).to_be_enabled()
        shot('export')
        dialog.get_by_label('位深').select_option('32')
        expect(dialog.get_by_label('目标空间')).to_have_value('linear-rec2020')
        expect(dialog.get_by_label('目标空间')).to_be_disabled()
        with page.expect_response(lambda r:'/api/export/' in r.url) as response:
            submit.click()
        info=response.value.json()
        assert info['depth']==32 and info['space']=='linear-rec2020'
        subprocess.run([ROOT/'.venv/Scripts/python.exe','-c',
            "from tifffile import imread as _read_tiff; from pathlib import Path; import sys; "
            "assert _read_tiff(Path(sys.argv[1])).shape==(768,1152,3)",info['path']],
            cwd=ROOT,check=True,env={**os.environ,'PHOTOCORE_PROJECT':str(root/'Library.pcore')})
        assert hashlib.sha256(path.read_bytes()).digest()==original
        page.set_viewport_size(dict(width=1186,height=850))
        printer=Path(os.environ.get('WINDIR','C:/Windows'))/'System32/spool/drivers/color/RSWOP.icm'
        if printer.is_file():
            key='icc-'+hashlib.sha256(printer.read_bytes()).hexdigest()
            page.locator('.cmTarget').filter(has=label('目标空间')).locator('input[type=file]').set_input_files(printer)
            expect(label('目标空间')).to_have_value(key)
            button('校样').click()
            expect(page.locator('.cmGraph polygon')).to_have_count(4)
            with page.expect_response(lambda r:'/api/view/' in r.url and (r.request.post_data_json or {}).get('paper')) as paper:
                label('模拟纸白和墨黑').check()
            assert paper.value.ok
            expect(page.locator('.cmCanvasTag')).to_contain_text('纸白')
            button('K').click()
            expect(page.locator('.cmGraph polygon')).to_have_count(1)
            page.get_by_text('峰值总墨量',exact=True).scroll_into_view_if_needed()
            shot('print')
            button('导出').click()
            dialog.get_by_role('button',name='沿用校样设置 · TIFF').click()
            expect(dialog.get_by_label('目标空间')).to_have_value(key)
            expect(dialog.get_by_label('位深')).to_have_value('16')
            expect(submit).to_be_enabled()
            with page.expect_response(lambda r:'/api/export/' in r.url) as response:
                submit.click()
            info=response.value.json()
            assert info['format']=='tif' and info['colorModel']=='CMYK' and info['space']==key
            expect(dialog).to_have_count(0)
            label('目标空间').select_option('srgb')
            expect(page.locator('.cmGraph polygon')).to_have_count(3)
        page.locator('header .language').click()
        expect(label('Exposure')).to_have_value('0.05')
        shot('english')
        page.locator('header .language').click()
        button('暗房').click()
        with page.expect_response(lambda r:'/api/export/' in r.url) as receipt:
            button('导出配方').click()
        recipe=Path(receipt.value.json()['path'])
        assert recipe.suffix=='.pp3'
        state=change(lambda:button('中性').click())
        assert state['develop']['exposure']==0
        state=change(lambda:page.locator('input[accept=".pp3"]').set_input_files(recipe))
        assert state['develop']['exposure']==.05 and state['develop']['sharpen']
        assert hashlib.sha256(path.read_bytes()).digest()==original
        browser.close()
        assert not errors,errors
        print('PASS: PP3 replay, ICC, diagnostic canvas, HSV, curves, sharpening, float export, sources unchanged')


if __name__=='__main__':
    run()
