"""Read known archives without extracting untrusted paths or running downloaded code."""
import hashlib
import json
from contextlib import ExitStack
from pathlib import Path
from zipfile import ZipFile

import cv2 as cv
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / '.runtime/calibration'
MODELS = ROOT / 'models'
MANIFEST = Path(__file__).with_name('sources.json')


def digest(path):
    with path.open('rb') as reader:
        return hashlib.file_digest(reader, 'sha256').hexdigest()


def verify():
    for name, source in json.loads(MANIFEST.read_text('utf8')).items():
        if digest(DATA / name) != source['sha256']:
            raise ValueError(f'Archive checksum mismatch: {name}')


def samples():
    """Group views by participant. Fashionpedia has no identity split, group by image."""
    with ExitStack() as stack:
        def read(name):
            return stack.enter_context(ZipFile(DATA / name))

        for name in ('neutral_front', 'smiling_front', 'neutral_left_3quarter', 'neutral_right_3quarter',
                     'neutral_left_profile', 'neutral_right_profile', 'imm'):
            z = read(name + '.zip')
            for path in sorted(z.namelist()):
                if not path.endswith('.jpg') or path.startswith('__'):
                    continue
                if name == 'imm':
                    group = 'imm' + path[:2]
                    view = ['diffuse', 'happy', 'turn_r', 'turn_l', 'spot', 'joker'][int(path[3])-1]
                else:
                    group = 'frl' + Path(path).stem[:3]
                    view = name
                yield group, view, z, path

        z = read('val_test2020.zip')
        seen = set()
        for part in ['val', 'test']:
            meta = json.loads((DATA / (part + '.json')).read_bytes())
            allowed = {x['id'] for x in meta['licenses'] if x['url'] in (
                'https://creativecommons.org/licenses/by/2.0/', 'https://creativecommons.org/licenses/by-sa/2.0/')}
            for item in meta['images']:
                path = 'test/' + item['file_name']
                if item['license'] not in allowed or path in seen or path not in z.NameToInfo:
                    continue
                seen.add(path)
                yield 'fp' + Path(path).stem, 'outfit', z, path


def holdout(group):
    # Stable 1/4 split before computing any quantile. Never split by lighting or view.
    return int(hashlib.sha256(group.encode()).hexdigest()[:8], 16) % 4 == 0


def decode(z, path):
    image = cv.imdecode(np.frombuffer(z.read(path), np.uint8), cv.IMREAD_COLOR)
    if image is None:
        raise ValueError(f'Cannot decode {path}')
    return image


def cache_file(group, view):
    return DATA / 'cache' / f'{group}-{view}.npz'


def extract():
    """Keep temporary arrays under ignored .runtime/, never save altered portraits."""
    import mediapipe as mp
    from collections import Counter
    verify()
    cv.setNumThreads(1)
    v = mp.tasks.vision
    (DATA / 'cache').mkdir(exist_ok=True)

    def model(name):
        return mp.tasks.BaseOptions(model_asset_path=str(MODELS / name))

    with ExitStack() as stack:
        face = stack.enter_context(v.FaceLandmarker.create_from_options(v.FaceLandmarkerOptions(
            base_options=model('face.task'), num_faces=2, min_face_detection_confidence=.35,
            min_face_presence_confidence=.35)))
        pose = stack.enter_context(v.PoseLandmarker.create_from_options(v.PoseLandmarkerOptions(
            base_options=model('pose.task'), num_poses=3, min_pose_detection_confidence=.35,
            min_pose_presence_confidence=.4)))
        seg = stack.enter_context(v.ImageSegmenter.create_from_options(v.ImageSegmenterOptions(
            base_options=model('selfie.tflite'), output_category_mask=True, output_confidence_masks=False)))
        tally = Counter()
        for i, (group, view, z, path) in enumerate(samples()):
            if i % 200 == 0:
                print(i, dict(tally), flush=True)
            target = cache_file(group, view)
            if target.exists():
                continue
            data = {}
            image = decode(z, path)
            h, w = image.shape[:2]
            def source(img):
                return mp.Image(image_format=mp.ImageFormat.SRGB, data=cv.cvtColor(img, cv.COLOR_BGR2RGB))
            if view == 'outfit':
                rows = pose.detect(source(image)).pose_landmarks
                if len(rows) == 1:
                    p = np.array([[a.x*w, a.y*h, a.visibility] for a in rows[0]])
                    if min(p[[11,12,23,24],2]) >= .6:
                        data['pose'] = p
            if view != 'outfit' or 'pose' in data:
                rows = face.detect(source(image)).face_landmarks
                if len(rows) == 1:
                    data['face'] = np.array([[a.x*w, a.y*h] for a in rows[0]])
            if 'pose' in data:
                p = data['pose']
                r = int(np.linalg.norm(p[11,:2]-p[12,:2])*.85)
                a,b = p[0,:2].astype(int)
                xx,yy = max(0,a-r), max(0,b-r)
                if 'face' not in data and r > 36 and 0<a<w and 0<b<h:
                    patch = image[yy:b+r, xx:a+r]
                    rows = face.detect(source(patch)).face_landmarks
                    if len(rows) == 1:
                        data['face'] = np.array([[lm.x*patch.shape[1]+xx,lm.y*patch.shape[0]+yy]
                                                 for lm in rows[0]])
            if data:
                factor = min(1., 640 / max(w, h))
                small = cv.resize(image, None, fx=factor, fy=factor, interpolation=cv.INTER_AREA)
                pred = seg.segment(source(small))
                data['mask'] = pred.category_mask.numpy_view().copy()
                tally[view] += 1
            np.savez_compressed(target, **data)
    print('Detected', dict(tally), flush=True)


if __name__ == '__main__':
    extract()
