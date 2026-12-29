"""Optional local inference assets. Download weights only, never send images."""
import subprocess,sys,hashlib
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
ROOT=Path(__file__).resolve().parents[1]
MP='https://storage.googleapis.com/mediapipe-models/'
SAM='https://github.com/CVHub520/X-AnyLabeling/releases/download/v2.0.0/sam_hq_vit_b_'
URLS={'matte.onnx':'https://github.com/danielgatis/rembg/releases/download/v0.0.0/vitmatte-small-distinctions-646.onnx',
      'face.task':MP+'face_landmarker/face_landmarker/float16/1/face_landmarker.task',
      'pose.task':MP+'pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task',
      'selfie.tflite':MP+'image_segmenter/selfie_multiclass_256x256/float32/1/selfie_multiclass_256x256.tflite',
      'encoder.onnx':SAM+'encoder.onnx','decoder.onnx':SAM+'decoder.onnx'}
SHA256={
 'matte.onnx':'d232841ac9d9657df3e62f6c92ed425ee25df18d337245cd8b903fc1ba183631',
 'pose.task':'59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a',
 'face.task':'64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff',
 'selfie.tflite':'c6748b1253a99067ef71f7e26ca71096cd449baefa8f101900ea23016507e0e0',
 'decoder.onnx':'137c01c207a5e09b3729f989e8090f9574684220ab874c33ff2e6d9716aa9ad3',
 'encoder.onnx':'f66f6a9e76cea50126bb041fefe5ca4026675f867d930b651ed17d72784e6ca2'}
def fetch(item):
    name,url=item
    dst=ROOT/'models'/name
    dst.parent.mkdir(exist_ok=True)
    if not dst.exists():
        tmp=dst.with_suffix(dst.suffix+'.part')
        res=subprocess.run(['curl.exe','--connect-timeout','20','--max-time','420','--retry','3','--retry-all-errors','-fsSL',url,'-o',str(tmp)])
        if res.returncode or tmp.stat().st_size<500000:
            print(name,'failed',flush=True);return False
    else:tmp=dst
    with tmp.open('rb') as f: actual=hashlib.file_digest(f,'sha256').hexdigest()
    if actual!=SHA256[name]:raise ValueError('Model checksum mismatch: '+name)
    if tmp!=dst:tmp.replace(dst)
    print(name,dst.stat().st_size,actual,flush=True)
    return True
if __name__=='__main__':
    with ThreadPoolExecutor(3) as pool: sys.exit(0 if all(list(pool.map(fetch,URLS.items()))) else 1)
