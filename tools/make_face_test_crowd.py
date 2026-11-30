#!/usr/bin/env python3
"""Make the synthetic test crowd for face attendance trials (P95) from the ControlFace10K zip.

    CUSTOM_HR_FACE_MODELS=/path/to/models python3 tools/make_face_test_crowd.py ControlFace10k.zip OUT.npz

ControlFace10K (HuMInGameLab, CC BY 4.0, https://huggingface.co/datasets/HuMInGameLab/ControlFace10K): 10,008
synthetic images, 3,336 synthetic people in folders `identity-<id>/`, three poses each. Every image goes through this
app's own face engine (`custom_hr/face_auraface.py`), so the crowd's numbers are made exactly as an enrolment's would
be; each person becomes one unit template, the mean of their poses. Writes `templates` (float16, people x 512) and
`model_id`. No picture is kept or written. About 20 minutes on a laptop.
"""
import argparse
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
IMAGE = re.compile(r'identity-([^/\\]+)[/\\][^/\\]+\.png$')


def make(zip_path, out, engine, limit=None):
    import cv2
    import numpy
    sums, counts, skipped = {}, {}, 0
    with zipfile.ZipFile(zip_path) as archive:
        names = sorted(n for n in archive.namelist() if IMAGE.search(n))[:limit]
        for k, name in enumerate(names):
            image = cv2.imdecode(numpy.frombuffer(archive.read(name), numpy.uint8), cv2.IMREAD_COLOR)
            if image is None:
                skipped += 1
                continue
            scale = min(1.0, 1280 / max(image.shape[:2]))  # the size the server keeps (service.decode_photo)
            if scale < 1:
                image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            try:
                vector = numpy.asarray(engine.embed(cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, 82])[1].tobytes()))
            except ValueError:
                skipped += 1
                continue
            person = IMAGE.search(name).group(1)
            sums[person] = sums.get(person, 0) + vector / numpy.linalg.norm(vector)
            counts[person] = counts.get(person, 0) + 1
            if k % 1000 == 0:
                print(f'{k}/{len(names)} images, {skipped} skipped', flush=True)
    people = sorted(sums)
    templates = numpy.stack([sums[p] / numpy.linalg.norm(sums[p]) for p in people]).astype(numpy.float16)
    numpy.savez_compressed(out, templates=templates, model_id=numpy.array(str(engine.model_id)))
    print(f'{out}: {len(people)} synthetic people from {sum(counts.values())} images ({skipped} skipped), '
          f'model {engine.model_id}')
    return len(people)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Make the synthetic test crowd (P95).')
    parser.add_argument('zip')
    parser.add_argument('out')
    parser.add_argument('--limit', type=int, help='only the first N images (a quick check)')
    args = parser.parse_args()
    from erpnext_drive_integrations.custom_hr.face_auraface import AuraFaceEngine
    make(args.zip, args.out, AuraFaceEngine(), args.limit)
