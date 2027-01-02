"""Local inference. Keep heavy imports off the interactive path."""
import hashlib, threading, json
from functools import lru_cache
from .media import ROOT,CACHE,put,proxy,cv,np,Path,io_lock,analysis_id

MODELS=ROOT/'models'
mutex=threading.Lock()
def rgb8(key,size=1600):
    return (proxy(key,size)>>8).astype('uint8')
from .inference import session
def decoder():return session('decoder')
@lru_cache(1)
def embedding(key):
    """One active image in RAM. Additional images remain on disk, keyed by immutable RGB."""
    import uuid
    path=CACHE/(analysis_id(key)+'.hq1.npz')
    image=proxy(key,1024)
    with io_lock:
        if path.exists():
            with np.load(path,allow_pickle=False) as cache:return image.shape[:2],cache['feat'],cache['extra']
    im=(image>>8).astype('float32')
    data=session('encoder').run(None,{'input_image':im})
    first,extra=data[0],np.stack(data[1:])
    tmp=path.with_suffix('.'+uuid.uuid4().hex+'.npz')
    try:
        np.savez(tmp,feat=first,extra=extra)
        tmp.replace(path)
    finally:tmp.unlink(missing_ok=True)
    return image.shape[:2],first,extra
def sam(key,points,box=None):
    """Points in normalized document coordinates, label 1=keep, 0=exclude."""
    if not points and not box:raise ValueError('需要一个目标点或选框')
    with mutex:
        (h,w),features,extra=embedding(key)
        feed={'image_embeddings':features,'interm_embeddings':extra}
        prompts=[list(t) for t in points]
        if box:
            x,y,r,b=box
            prompts.extend([[x,y,2],[r,b,3]])
        else:prompts.append([0,0,-1])
        coords=np.array(prompts,'float32')
        feed.update(point_coords=coords[None,:,:2]*np.array([w,h],'float32'),
                    point_labels=coords[None,:,2],mask_input=np.zeros((1,1,256,256),'float32'),
                    has_mask_input=np.zeros(1,'float32'),orig_im_size=np.array([h,w],'float32'))
        masks,scores,_=decoder().run(None,feed)
        pred=masks[0,0]
        alpha=np.clip(.5+pred*.8,0,1)
        return put((alpha*65535).round().astype('uint16'))
def mp_data(key,task,part='person'):
    import mediapipe as mp
    v=mp.tasks.vision
    def base(name):return mp.tasks.BaseOptions(model_asset_path=str(MODELS/name))
    pose=task in ('pose','pose_fit')
    hints=landmarks(key,'face') if pose else []
    with mutex:
        image=rgb8(key)
        source=mp.Image(image_format=mp.ImageFormat.SRGB,data=image)
        if task in ('region','portrait_masks'):
            opt=v.ImageSegmenterOptions(base_options=base('selfie.tflite'),output_confidence_masks=True)
            with v.ImageSegmenter.create_from_options(opt) as model:
                pred=model.segment(source)
                if task=='portrait_masks':
                    return {name:np.clip((mask.numpy_view().squeeze()-.12)/.76,0,1)
                            for name,mask in zip(('background','hair','body','face','clothes','accessories'),
                                                pred.confidence_masks)}
                ix=['person','hair','body','face','clothes','accessories'].index(part)
                mask=pred.confidence_masks[ix].numpy_view().squeeze().copy()
                if ix==0: mask=1-mask
                # The classifier assigns a small residual to every class even on clear background.
                # Clamp the tails so a full-opacity cutout and a true zero lock are both possible.
                coverage=np.clip((mask-.12)/.76,0,1)
                return put(np.rint(coverage*65535).astype('uint16'))
        if pose:
            opts=v.PoseLandmarkerOptions(base_options=base('pose.task'),num_poses=4,min_pose_detection_confidence=.20,min_pose_presence_confidence=.22)
            with v.PoseLandmarker.create_from_options(opts) as model:
                faces=model.detect(source).pose_landmarks
                # A small subject full of clothing detail may be overlooked at full frame.
                if not faces:
                    h,w=image.shape[:2]
                    for hint in hints:
                        xy=np.array(hint)*[w,h]
                        u=np.linalg.norm(xy[234]-xy[454])
                        cx,cy=xy[1]
                        if u<10:continue
                        x0,y0=max(0,int(cx-4*u)),max(0,int(cy-1.8*u))
                        crop=np.ascontiguousarray(image[y0:int(cy+8*u),x0:int(cx+4*u)])
                        rows=model.detect(mp.Image(image_format=mp.ImageFormat.SRGB,data=crop)).pose_landmarks
                        for row in rows:
                            nose=row[0]
                            if np.hypot(x0+nose.x*crop.shape[1]-cx,y0+nose.y*crop.shape[0]-cy)>.5*u:continue
                            if min(row[11].visibility,row[12].visibility)<.6:continue
                            for point in row:
                                point.x=(x0+point.x*crop.shape[1])/w
                                point.y=(y0+point.y*crop.shape[0])/h
                            faces.append(row)
                            break
        else:
            opts=v.FaceLandmarkerOptions(base_options=base('face.task'),num_faces=6,min_face_detection_confidence=.35,min_face_presence_confidence=.35)
            with v.FaceLandmarker.create_from_options(opts) as model:
                faces=model.detect(source).face_landmarks
                # Small faces get a second pass on overlapping windows.
                if not faces:
                    h,w=image.shape[:2]
                    for y in (0,h//4,h//2):
                        for x in (w//4,0,w//2):
                            tile=np.ascontiguousarray(image[y:y+h//2,x:x+w//2])
                            got=model.detect(mp.Image(image_format=mp.ImageFormat.SRGB,data=tile)).face_landmarks
                            for row in got:
                                for p in row:p.x=(p.x*tile.shape[1]+x)/w;p.y=(p.y*tile.shape[0]+y)/h
                                if not any(abs(row[1].x-r[1].x)+abs(row[1].y-r[1].y)<.03 for r in faces):faces.append(row)
        if task=='pose_fit':
            return [[[round(p.x,6),round(p.y,6),round(min(p.visibility,p.presence),4)]
                     for p in row] for row in faces]
        return [[[round(p.x,6),round(p.y,6)] for p in row] for row in faces]

def landmarks(key,kind):
    target=CACHE/(analysis_id(key)+'.'+kind+'.json')
    with io_lock:
        if target.exists():return json.loads(target.read_text())
    # Keep the public two-coordinate format and share the confidence-aware fit.
    if kind=='pose':
        return [[p[:2] for p in row] for row in landmarks(key,'pose_fit')]
    result=mp_data(key,kind)
    if result:
        import uuid
        tmp=target.with_suffix('.'+uuid.uuid4().hex+'.tmp')
        tmp.write_text(json.dumps(result));tmp.replace(target)
    return result
def refine(key,alpha):
    """Guided edge filter. Preserve confident interior and exterior."""
    img=rgb8(key,3000)
    a=cv.resize(alpha,(img.shape[1],img.shape[0]),interpolation=cv.INTER_LINEAR).astype('float32')/65535.
    guide=cv.cvtColor(img,cv.COLOR_RGB2GRAY).astype('float32')/255.
    out=cv.ximgproc.guidedFilter(guide,a,10,0.0009)
    out=np.where(cv.dilate(a,np.ones((15,15),'uint8'))<.005,0,out)
    out=np.where(cv.erode(a,np.ones((15,15),'uint8'))>.995,1,out)
    return put((out.clip(0,1)*65535).round().astype('uint16'))


def matte_session():return session('matte')
def matte(key,alpha):
    """ViTMatte-S predicts fractional coverage only. Keep known trimap pixels untouched."""
    with mutex:
        src=rgb8(key,2048)
        rgb=cv.resize(src,(1024,1024),interpolation=cv.INTER_AREA)
        rough=cv.resize(alpha,(1024,1024),interpolation=cv.INTER_AREA)
        band=cv.getStructuringElement(cv.MORPH_ELLIPSE,(13,13))
        fg=cv.erode(rough,band)>55000
        if not fg.any():fg=cv.erode(rough,band)>45000
        bg=cv.dilate(rough,band)<5500
        if not fg.any() or not bg.any(): raise ValueError('前景或背景太小，请先补选，或使用优化边缘')
        data=np.full((1,4,1024,1024),.5,'float32')
        data[0,:3]=rgb.transpose(2,0,1)/np.float32(255)
        data[0,3,fg]=1
        data[0,3,bg]=0
        net=matte_session()
        a=net.run(None,{net.get_inputs()[0].name:data})[0][0,0]
        if a.shape!=rough.shape or not np.isfinite(a).all():raise ValueError('模型返回的边缘数据无效')
        a[fg]=1
        a[bg]=0
        return put(np.rint(np.clip(a,0,1)*65535).astype(np.uint16))
