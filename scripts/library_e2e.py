"""Run with system Playwright after building web. Uses only a new temporary project."""
import hashlib
import os
import socket
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from PIL import Image,ImageDraw
from playwright.sync_api import sync_playwright,expect
from photocore import Studio,ROOT


@contextmanager
def temporary_studio():
    with tempfile.TemporaryDirectory(dir=ROOT/'.runtime') as folder:
        root=Path(folder)
        project=root/'Library.pcore'
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            port=sock.getsockname()[1]
        assert port!=7926
        key=ROOT/'.runtime'/f'agent-{port}.key'
        assert not key.exists()
        env=dict(os.environ,PHOTOCORE_PROJECT=str(project),PHOTOCORE_PORT=str(port),PHOTOCORE_AUTO_UI='0')
        server=subprocess.Popen([ROOT/'.venv/Scripts/python.exe','-m','app.server'],cwd=ROOT,env=env,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try:
            client=Studio(port,thread='')
            for _ in range(100):
                if server.poll() is not None:raise RuntimeError('Test server exited')
                try:
                    status=client.request('doctor')
                except (FileNotFoundError,ConnectionRefusedError):
                    time.sleep(.1)
                    continue
                assert Path(status['project'])==project
                break
            else:raise TimeoutError('Test server not ready')
            yield root,client
        finally:
            server.terminate()
            server.wait(timeout=10)
            key.unlink(missing_ok=True)


def run():
    with temporary_studio() as (root,client),sync_playwright() as pw:
        folder=root/'Samples'
        folder.mkdir()
        for n in range(39):
            img=Image.new('RGB',(420,300),(40+n*4,66,99))
            draw=ImageDraw.Draw(img)
            draw.ellipse((48+4*n,32,242+4*n,225),fill=(240,181,116))
            draw.text((30,250),f'PHOTO {n:02}',fill='white')
            img.save(folder/f'photo-{n:02}.jpg',quality=97)
        digest=lambda:{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()}
        originals=digest()
        assert client.index(folder)['count']==39
        for item in client.catalog()['items'][:3]:client.open_source(item['id'])
        doc=client.docs()[0]['id']
        client.edit(doc,0,patch={'tone':{'ev':.2}})
        browser=pw.chromium.launch(channel='chrome',headless=True)
        p=browser.new_page(locale='zh-CN',viewport={'width':1240,'height':860})
        p.set_default_timeout(8000)
        errors=[]
        p.on('pageerror',lambda e:errors.append(str(e)))
        p.on('response',lambda r:errors.append(str(r.status)+' '+r.url) if r.status>=400 else None)
        btn=lambda name:p.get_by_role('button',name=name,exact=True)
        def shot(name):
            p.screenshot(path=str(ROOT/'.runtime'/('qa-library-'+name+'.png')))
            assert p.locator('.library').evaluate('(e)=>e.scrollWidth<=e.clientWidth')
        def confirm():
            p.locator('.libraryConfirm .primary').click()
            expect(p.locator('.libraryConfirm')).to_have_count(0)
        photos=p.locator('.contact button')
        strip=p.locator('.strip button')
        try:
            p.goto(f'http://127.0.0.1:{client.port}/?doc={doc}')
            expect(strip).to_have_count(3)
            p.get_by_title('打开本地图库').click()
            expect(photos).to_have_count(36)
            btn('多选').click()
            photos.first.click()
            p.get_by_title('下一页').click()
            expect(photos).to_have_count(3)
            photos.first.click()
            btn('移除所选 (2)').click()
            p.keyboard.press('Escape')
            expect(p.locator('.libraryConfirm')).to_have_count(0)
            assert client.catalog()['total']==39
            btn('移除所选 (2)').click()
            confirm()
            expect(photos).to_have_count(1)
            assert client.catalog()['total']==37
            btn('底部胶卷').click()
            expect(photos).to_have_count(3)
            btn('多选').click()
            photos.first.click()
            photos.nth(1).click()
            shot('select')
            btn('移除所选 (2)').click()
            confirm()
            expect(strip).to_have_count(1)
            expect(photos).to_have_count(1)
            btn('清空胶卷').click()
            confirm()
            expect(strip).to_have_count(0)
            expect(p.locator('.library')).to_be_visible()
            expect(p.locator('.empty')).to_be_visible()
            assert 'doc=' not in p.url
            p.reload()
            btn('本地图库').click()
            btn('底部胶卷').click()
            btn('查看已收起').click()
            expect(photos).to_have_count(3)
            p.set_viewport_size({'width':390,'height':750})
            shot('hidden')
            btn('多选').click()
            btn('全选本页').click()
            btn('恢复所选 (3)').click()
            expect(strip).to_have_count(3)
            assert client.get(doc)['state']['tone']['ev']==.2
            btn('磁盘占用').click()
            expect(btn('清理缓存')).to_be_enabled()
            shot('storage')
            btn('清理缓存').click()
            shot('confirm')
            confirm()
            expect(p.locator('.libraryStorage [role=status]')).to_contain_text('已清理')
            expect(btn('清理缓存')).to_be_disabled()
            assert client.request('storage')['reclaimable']==0
            p.get_by_title('关闭图库').click()
            p.reload()
            expect(strip).to_have_count(3)
            expect(p.locator('.frame img').first).to_be_visible()
            p.get_by_title('English').click()
            p.get_by_title('Open library').click()
            expect(photos).to_have_count(36)
            btn('Select').click()
            btn('Select page').click()
            shot('narrow')
            btn('Cancel').click()
            p.get_by_placeholder('Search files').fill(client.catalog()['items'][0]['name'])
            expect(photos).to_have_count(1)
            photos.first.click()
            expect(p.locator('.library')).to_have_count(0)
            p.get_by_title('Open library').click()
            btn('Storage').click()
            expect(btn('Clear cache')).to_be_enabled()
            p.set_viewport_size({'width':1240,'height':860})
            shot('en')
            assert digest()==originals and not errors,errors
            print('PASS: catalog, filmstrip, restore, history, cache, originals, bilingual layout')
        except Exception:
            p.screenshot(path=str(ROOT/'.runtime'/'qa-library-failure.png'))
            print(errors)
            raise
        finally:
            browser.close()


if __name__=='__main__':run()
