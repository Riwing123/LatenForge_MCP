"""Offline exchange with an external editor. Never uploads source material."""
from .actions import freeze_mask
from .pixels import big_lock,render
from .media import PROJECT,cv,np,Image,SRGB,uuid,json,filehash
from .state import Conflict

def prepare(d,base,rect=None,padding=128):
    if d['rev']!=base or d['paused']:raise Conflict('请检查接管状态和文档版本')
    if not 0<=padding<=2048:raise ValueError('上下文边距需在 0~2048 像素')
    with big_lock:
        w,h=d['meta']['w'],d['meta']['h']
        a=None
        if rect is None:
            a=freeze_mask(d)
            x,y,tw,th=cv.boundingRect((a>0).astype('uint8'))
            right,bottom=min(w,x+tw+padding),min(h,y+th+padding)
            x,y=max(0,x-padding),max(0,y-padding)
            rect=[x,y,right-x,bottom-y]
        x,y,tw,th=map(int,rect)
        if min(x,y)<0 or min(tw,th)<=0 or x+tw>w or y+th>h or tw*th>16000000:
            raise ValueError('请在画面内指定不超过 1600 万像素的局部范围')
        roi=a[y:y+th,x:x+tw] if a is not None else freeze_mask(d,(x,y,tw,th))
        if not roi.any():raise ValueError('选区和目标没有重合')
        rgb=render(d,rect=[x,y,tw,th])
        folder=PROJECT/'exchange'/uuid.uuid4().hex
        folder.mkdir(parents=True)
        source=folder/'source.png'
        matte=folder/'selection.png'
        mask=folder/'edit-mask.png'
        Image.fromarray((rgb>>8).astype('uint8')).save(source,icc_profile=SRGB)
        Image.fromarray(roi).save(matte)
        exterior=Image.new('RGBA',(tw,th),'white')
        exterior.putalpha(Image.fromarray(255-(roi>>8).astype('uint8')))
        exterior.save(mask)
        result=dict(doc=d['meta']['id'],base=base,head=d['head'],rect=[x,y,tw,th],
                    source=str(source),selection=str(matte),transparent_edit_mask=str(mask),
                    sha256=filehash(source),mask_sha256=filehash(matte))
        (folder/'request.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
        return result
