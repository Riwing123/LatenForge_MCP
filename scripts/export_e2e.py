"""Real browser coverage of the export dialog using a disposable studio."""
import hashlib
from pathlib import Path
from struct import unpack

from PIL import Image, ImageDraw
from playwright.sync_api import expect, sync_playwright

from photocore import ROOT
from scripts.library_e2e import temporary_studio


def run():
    with temporary_studio() as (root, client), sync_playwright() as pw:
        original = root/'Studio test - long photo name - 文件名在小屏应当省略 - 0123456789.jpg'
        photo = Image.new('RGB',(960,1440),'#64afd7')
        draw = ImageDraw.Draw(photo)
        draw.ellipse((310,70,2210,1970),outline='#eddad0',width=16)
        for i,color in enumerate(['#0576ab','#f9bc22','#e34f52']):
            x,y = [439,310,379][i], [300,770,1220][i]
            draw.line((x,y-90,1050,920),fill='#eddad0',width=13)
            draw.rounded_rectangle((x-86,y-95,x+86,y+95),34,color)
            draw.rounded_rectangle((x-74,y-62,x+74,y+54),22,'#b9d6db')
            draw.line((x,y-70,x,y+86),fill=color,width=8)
        photo.save(original,quality=95)
        digest = hashlib.sha256(original.read_bytes()).digest()
        d = client.link(original)
        doc = d['meta']['id']
        d = client.edit(doc,d['rev'],'stroke',stroke={'kind':'brush','radius':46,'points':[[150,170],[440,290]]})
        d = client.edit(doc,d['rev'],'fill','局部颜色',color='#e89561',opacity=.65)
        browser = pw.chromium.launch(channel='chrome',headless=True)
        page = browser.new_page(locale='zh-CN',viewport={'width':1440,'height':900})
        page.set_default_timeout(12500)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('response',lambda r:errors.append(str(r.status)+' '+r.url) if r.status>=400 else None)
        dialog=page.locator('.exportBox')
        button=lambda name:page.get_by_role('button',name=name,exact=True)
        submit=dialog.locator('button[type=submit]')
        def shot(key, width, height):
            page.set_viewport_size(dict(width=width,height=height))
            expect(submit).to_be_enabled()
            page.wait_for_timeout(220)
            page.screenshot(path=ROOT/'.runtime'/('qa-export-'+key+'.png'))
            for selector in ['.exportBox','.exFields','.exBottom']:
                assert page.locator(selector).evaluate('el=>el.scrollWidth<=el.clientWidth+1'),(key,selector)
            assert submit.bounding_box()['y']+submit.bounding_box()['height']<=height
        def save():
            with page.expect_response(lambda r:'/api/export/' in r.url,timeout=30000) as resp:
                submit.click()
            item=resp.value.json()
            expect(dialog).to_have_count(0)
            expect(page.locator('.toast a')).to_contain_text(item['name'])
            file=Path(item['path'])
            assert file.is_relative_to(root/'Library.pcore/exports') and file.stat().st_size==item['bytes']
            return file
        try:
            page.goto(f'http://127.0.0.1:{client.port}/?doc={doc}')
            button('导出').click()
            shot('jpeg',1440,900)
            button('PSD').click()
            dialog.get_by_label('附带隐藏的原始底图').check()
            dialog.get_by_label('宽度',exact=True).fill('720')
            expect(dialog.get_by_label('高度',exact=True)).to_have_value('1080')
            file_name=dialog.get_by_label('文件名',exact=True)
            file_name.fill('../outside')
            expect(submit).to_be_disabled()
            file_name.fill('分层测试')
            shot('psd',1440,900)
            shot('medium',768,810)
            shot('narrow',350,674)
            shot('phone',390,844)
            assert not list((root/'Library.pcore/exports').iterdir())
            path=save()
            assert path.name=='分层测试.psd'
            with path.open('rb') as f:
                header=f.read(26)
                assert header.startswith(b'8BPS') and unpack('>IIHH',header[14:])==(1080,720,16,3)
            button('导出').click()
            button('PNG').click()
            dialog.get_by_label('内容',exact=True).select_option('cutout')
            button('25%').click()
            shot('mask',390,844)
            with Image.open(save()) as im:
                assert im.mode=='RGBA' and im.size==(240,360)
            page.set_viewport_size(dict(width=1150,height=760))
            button('导出').click()
            dialog.get_by_label('预设',exact=True).select_option('share')
            button('锁定宽高比').click()
            dialog.get_by_label('高度',exact=True).fill('630')
            dialog.get_by_label('分辨率',exact=True).fill('200')
            with Image.open(save()) as im:
                assert im.size==(960,630) and im.info['dpi']==(200,200) and im.info['progressive']
            button('EN').click()
            button('Export').click()
            button('WebP').click()
            dialog.get_by_label('Lossless').check()
            shot('english',960,720)
            page.keyboard.press('Escape')
            expect(dialog).to_have_count(0)
            assert not errors,errors
            assert client.get(doc)['head']==d['head'] and digest==hashlib.sha256(original.read_bytes()).digest()
            print('PASS export, preview, PSD, cutout, JPEG, WebP, safety and responsive layouts')
        finally:
            browser.close()


if __name__=='__main__':
    run()
