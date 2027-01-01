import os,sys,asyncio,base64,io,json
from PIL import Image
from mcp.client.stdio import StdioServerParameters,stdio_client
from mcp.client.session import ClientSession
from photocore import ROOT, Studio
async def run(studio):
    # A one-shot stdio test client closes its entire process tree on Windows.
    # Keep the shared studio owned by the caller across MCP sessions.
    doc=studio.docs()[0]
    env={'PHOTOCORE_PORT':str(studio.port),'PHOTOCORE_AUTO_UI':'0'}
    async with stdio_client(StdioServerParameters(command=sys.executable,args=['mcp_bridge.py'],env=env)) as (r,w):
        async with ClientSession(r,w) as s:
            init=await s.initialize()
            assert init.instructions==(ROOT/'AGENTS.md').read_text(encoding='utf-8')
            assert 'open_in_codex' in init.instructions and 'codexPanel' in init.instructions
            names=[t.name for t in (await s.list_tools()).tools]
            assert {'pc_design','pc_field','pc_compute','pc_contexts','pc_next_event','pc_finish_event','pc_apply_event','pc_canvas','pc_connect','pc_link','pc_progress'}<=set(names)
            assert {'pc_color','pc_profiles','pc_import_profile','pc_sample'}<=set(names)
            assert 'pc_develop' in names
            native=await s.call_tool('pc_develop',{'doc':doc['id'],'full':True})
            assert not native.is_error
            config=native.structured_content or json.loads(native.content[0].text)
            assert config['engine']=='RawTherapee' and 'pp3' in config
            for source in ('standard','neutral','unclipped','current'):
                args={'doc':doc['id'],'source':source,'rect':[10,10,128,128]}
                if source=='current':args['patch']={'develop':{'exposure':.65},'mask':{'invert':True},'tone':{'localEV':.2}}
                image=await s.call_tool('pc_view',args)
                assert not image.is_error and image.content[0].type=='image'
            profiles=await s.call_tool('pc_profiles',{})
            assert not profiles.is_error
            analysis=await s.call_tool('pc_color',{'doc':doc['id'],'space':'display-p3','dither':True})
            assert not analysis.is_error
            sample=await s.call_tool('pc_sample',{'doc':doc['id'],'x':64,'y':64,'radius':2})
            assert not sample.is_error
            result=sample.structured_content or json.loads(sample.content[0].text)
            assert result['model']=='RGB' and len(result['rgb16'])==3 and result['pixels']==25
            print(names)
            assert {'pc_get_aesthetics','pc_set_aesthetics'}<=set(names)
            prefs=await s.call_tool('pc_get_aesthetics',{})
            assert not prefs.is_error
            current=prefs.structured_content or json.loads(prefs.content[0].text)
            assert current==studio.aesthetics()
            diagnostic=await s.call_tool('pc_compute',{})
            assert not diagnostic.is_error
            assert not (await s.call_tool('pc_contexts',{})).is_error
            assert not (await s.call_tool('pc_next_event',{'key':'no-such-task'})).is_error
            docs=await s.call_tool('pc_docs',{})
            print('Document query completed')
            assert not docs.is_error
            assert not (await s.call_tool('pc_progress',{'doc':doc['id'],'title':'QA','status':'done'})).is_error
            p=await s.call_tool('pc_view',{'doc':doc['id'],'rect':[12,12,128,128]})
            print('ROI read completed')
            assert not p.is_error and p.content[0].type=='image'
            info=await s.call_tool('pc_get',{'doc':doc['id'],'compact':True})
            data=info.structured_content or json.loads(info.content[0].text)
            assert 'codexPanel' not in data  # This client explicitly requested quiet mode.
            if current['text'] or current['references']:
                assert data['photoGuidance']['aesthetics']==current
            else:assert 'aesthetics' not in data['photoGuidance']
            policy=data['photoGuidance']['toolPolicy']
            assert policy in init.instructions and '自主判断是否使用 ImageGen' in policy
            assert '本地方法能可靠达到目标时，不调用 ImageGen' in policy
            assert 'heal' in data['photoGuidance']['tools']['OpenCV · 局部修复']['call']
            assert data['photoGuidance']['instructions']==studio.request('prompts')['settings']['instructions']
            assert data['rev']==doc['rev'] and 'strokeCount' in data['mask'] and 'state' not in data
            for source,fmt in [('mask','PNG'),('current','JPEG')]:
                small=await s.call_tool('pc_view',{'doc':doc['id'],'rect':[12,12,128,96],'preview_edge':64,'source':source})
                assert not small.is_error
                with Image.open(io.BytesIO(base64.b64decode(small.content[0].data))) as image:
                    assert image.size==(64,48) and image.format==fmt
                    if source=='mask':assert image.mode=='L'
            preview=await s.call_tool('pc_view',{'doc':doc['id'],'rect':[12,12,128,128],
                'patch':{'warp':{'title':'Preview','controls':[{'id':'test','label':'test','value':1,'pulls':[{'x':60,'y':60,'dx':5,'r':30}]}]}}})
            assert not preview.is_error and preview.content[0].type=='image'
            heal=await s.call_tool('pc_view',{'doc':doc['id'],'rect':[58,58,5,5],
                'patch':{'heal':{'spots':[[60,60,4]]}}})
            assert not heal.is_error and heal.content[0].type=='image'
            with Image.open(io.BytesIO(base64.b64decode(heal.content[0].data))) as image:
                assert image.size==(5,5) and image.format=='PNG'
            assert studio.get(doc['id'])['rev']==doc['rev']
if __name__=='__main__':
    from scripts.qa_studio import temporary_studio
    with temporary_studio() as (folder,studio):
        path=folder/'chart.png'
        Image.linear_gradient('L').convert('RGB').save(path)
        studio.link(path)
        asyncio.run(run(studio))
