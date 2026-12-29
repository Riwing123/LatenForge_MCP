import sys,asyncio
from mcp.client.stdio import StdioServerParameters,stdio_client
from mcp.client.session import ClientSession
async def run():
    async with stdio_client(StdioServerParameters(command=sys.executable,args=['mcp_bridge.py'])) as (r,w):
        async with ClientSession(r,w) as s:
            await s.initialize()
            names=[t.name for t in (await s.list_tools()).tools]
            assert {'pc_design','pc_field','pc_compute','pc_contexts','pc_next_event','pc_finish_event','pc_apply_event','pc_canvas','pc_connect'}<=set(names)
            print(names)
            diagnostic=await s.call_tool('pc_compute',{})
            assert not diagnostic.is_error
            assert not (await s.call_tool('pc_contexts',{})).is_error
            assert not (await s.call_tool('pc_next_event',{'key':'no-such-task'})).is_error
            docs=await s.call_tool('pc_docs',{})
            print('Document query completed')
            assert not docs.is_error
            from photocore import Studio
            doc=Studio().docs()[0]
            p=await s.call_tool('pc_view',{'doc':doc['id'],'rect':[12,12,128,128]})
            print('ROI read completed')
            assert not p.is_error and p.content[0].type=='image'
            preview=await s.call_tool('pc_view',{'doc':doc['id'],'rect':[12,12,128,128],
                'patch':{'warp':{'title':'Preview','controls':[{'id':'test','label':'test','value':1,'pulls':[{'x':60,'y':60,'dx':5,'r':30}]}]}}})
            assert not preview.is_error and preview.content[0].type=='image'
            assert Studio().get(doc['id'])['rev']==doc['rev']
if __name__=='__main__':asyncio.run(run())
