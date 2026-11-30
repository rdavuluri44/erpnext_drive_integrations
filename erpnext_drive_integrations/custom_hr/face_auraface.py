"""The face engine of P95: YuNet finds the face, AuraFace says who it is, MiniFASNet says whether it is a live face.

Adopted on 29 November 2026 (owner and MD, after the phone trial; adoption check in docs/decisions.md). It replaces
OpenCV Zoo's SFace, which the trial showed matching synthetic strangers above its own threshold. The models are
fetched into the ERP add-on image with checksums (deployment/face-models.json, tools/fetch_face_models.py) into
`/opt/face-models` (override with the environment variable CUSTOM_HR_FACE_MODELS). Switched on per site with site
config `custom_hr_face` -> `engine`: `erpnext_drive_integrations.custom_hr.face_auraface.AuraFaceEngine`.

`examine(jpeg_bytes)` returns AuraFace's 512 numbers for the one clear face in the photograph and MiniFASNet's chance
(0 to 1) that it is a live face rather than a print or a screen; `embed` returns the numbers only. Both raise
ValueError when there is no face, more than one, or the face is too small. The supervisor photographs one worker at a
time, so a second face is a reason to retake the photograph rather than to guess.

The face is lined up to the ArcFace layout (112 x 112) by the scale, turn and shift that best fit YuNet's five points
(least squares), the same line-up the phone trial used; changing it changes the templates, so `model_id` would change.
"""
import os
import threading
from pathlib import Path

MODELS = Path(os.environ.get('CUSTOM_HR_FACE_MODELS', '/opt/face-models'))
DETECTOR = 'face_detection_yunet_2023mar.onnx'
RECOGNISER = 'auraface_glintr100.onnx'
LIVENESS = (('MiniFASNetV2.onnx', 2.7), ('MiniFASNetV1SE.onnx', 4.0))  # each model with its face-box scale
MIN_SCORE = 0.8     # YuNet detection confidence (0.9 refused a smaller copy of a clear face in the first engine test)
MIN_FACE = 80       # pixels, the shorter side of the detected face box
MAX_SIZES = 8       # detectors kept for different photo sizes
# The ArcFace face layout: the eye on the picture's left, the other eye, nose tip, mouth corners left and right. YuNet
# gives its five points in this order.
ARC = ((38.2946, 51.6963), (73.5318, 51.5014), (56.0252, 71.7366), (41.5493, 92.3655), (70.7299, 92.2041))
_LOCK = threading.RLock()  # OpenCV's networks are not safe to run from two threads at once; re-entered by _models
_LOADED = {}


def _models(folder):
    import cv2
    with _LOCK:
        if folder not in _LOADED:
            for name in (DETECTOR, RECOGNISER, 'model-id', *(name for name, _ in LIVENESS)):
                if not (folder / name).is_file():
                    raise RuntimeError(f'Face model file missing: {folder / name}')
            recogniser = cv2.dnn.readNetFromONNX(str(folder / RECOGNISER))
            liveness = [(cv2.dnn.readNetFromONNX(str(folder / name)), scale) for name, scale in LIVENESS]
            _LOADED[folder] = ({}, recogniser, liveness, (folder / 'model-id').read_text(encoding='utf-8').strip())
        return _LOADED[folder]


def _detector(folder, size):
    """One detector per photo size: with OpenCV 5's graph engine, setInputSize after creation has no effect
    (found in the P95 engine test, 26 November 2026), so the size is given at creation. A few sizes are kept."""
    import cv2
    detectors = _models(folder)[0]
    if size not in detectors:
        if len(detectors) >= MAX_SIZES:
            detectors.pop(next(iter(detectors)))
        detectors[size] = cv2.FaceDetectorYN.create(str(folder / DETECTOR), '', size, MIN_SCORE, 0.3, 5000)
    return detectors[size]


def line_up_matrix(points):
    """The 2 x 3 matrix (scale, turn, shift; no mirroring) that best moves the five points onto the ArcFace layout."""
    sx = sum(p[0] for p in points) / 5
    sy = sum(p[1] for p in points) / 5
    dx = sum(p[0] for p in ARC) / 5
    dy = sum(p[1] for p in ARC) / 5
    dot = cross = norm = 0.0
    for (px, py), (qx, qy) in zip(points, ARC):
        ax, ay, bx, by = px - sx, py - sy, qx - dx, qy - dy
        dot += ax * bx + ay * by
        cross += ax * by - ay * bx
        norm += ax * ax + ay * ay
    if norm == 0:
        raise ValueError('the face points are all in one place')
    a, b = dot / norm, cross / norm
    return [[a, -b, dx - (a * sx - b * sy)], [b, a, dy - (b * sx + a * sy)]]


def _live(image, box, net, scale):
    """MiniFASNet's chance of a live face: the face box widened by the model's scale, 80 x 80, BGR, 0 to 255.

    The widened box is moved back inside the photograph rather than cut off, as Silent-Face's own `_get_new_box`
    does, so a face near the edge is not stretched. The ONNX files give raw scores (logits), hence the softmax
    (checked on 29 November 2026: live synthetic photos 0.81 to 0.97, which a second softmax could not reach)."""
    import cv2
    import numpy
    height, width = image.shape[:2]
    x, y, w, h = (float(v) for v in box)
    w, h = max(w, 1.0), max(h, 1.0)
    s = min((height - 1) / h, (width - 1) / w, scale)
    cx, cy = x + w / 2, y + h / 2
    left, top, right, bottom = cx - w * s / 2, cy - h * s / 2, cx + w * s / 2, cy + h * s / 2
    if left < 0:
        right, left = right - left, 0
    if top < 0:
        bottom, top = bottom - top, 0
    if right > width - 1:
        left, right = left - (right - width + 1), width - 1
    if bottom > height - 1:
        top, bottom = top - (bottom - height + 1), height - 1
    x1, y1, x2, y2 = int(left), int(top), int(right), int(bottom)
    if x2 <= x1 or y2 <= y1:
        return 0.0
    crop = cv2.resize(image[y1:y2 + 1, x1:x2 + 1], (80, 80))
    net.setInput(cv2.dnn.blobFromImage(crop, 1.0, (80, 80), (0, 0, 0), swapRB=False, crop=False))
    out = net.forward().flatten()[:3].astype(numpy.float64)
    e = numpy.exp(out - out.max())
    return float(e[1] / e.sum())


class AuraFaceEngine:
    def __init__(self, folder=None):
        self.folder = Path(folder or MODELS)
        self.model_id = _models(self.folder)[3]

    def examine(self, jpeg_bytes):
        import cv2
        import numpy
        image = cv2.imdecode(numpy.frombuffer(jpeg_bytes, dtype=numpy.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError('not an image')
        _, recogniser, liveness, _ = _models(self.folder)
        height, width = image.shape[:2]
        with _LOCK:
            _, faces = _detector(self.folder, (width, height)).detect(image)
            faces = [] if faces is None else [f for f in faces if f[14] >= MIN_SCORE]
            if len(faces) != 1:
                raise ValueError('no single clear face' if not faces else 'more than one face')
            face = faces[0]
            if min(face[2], face[3]) < MIN_FACE:
                raise ValueError('the face is too small; come closer')
            points = [(float(face[4 + 2 * i]), float(face[5 + 2 * i])) for i in range(5)]
            matrix = numpy.array(line_up_matrix(points), dtype=numpy.float64)
            aligned = cv2.warpAffine(image, matrix, (112, 112), flags=cv2.INTER_LINEAR)
            recogniser.setInput(cv2.dnn.blobFromImage(aligned, 1 / 127.5, (112, 112), (127.5, 127.5, 127.5), swapRB=True))
            vector = recogniser.forward().flatten()
            live = sum(_live(image, face[:4], net, scale) for net, scale in liveness) / len(liveness)
        return [float(x) for x in vector], live

    def embed(self, jpeg_bytes):
        return self.examine(jpeg_bytes)[0]
