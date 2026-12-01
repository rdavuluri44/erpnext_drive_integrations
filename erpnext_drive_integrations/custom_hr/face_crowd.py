"""The synthetic test crowd for face attendance trials (P95; owner and MD, 29 November 2026). Test sites only.

3,336 synthetic people from ControlFace10K (HuMInGameLab, CC BY 4.0; https://huggingface.co/datasets/HuMInGameLab/
ControlFace10K), each kept as one AuraFace template (the mean of its three poses), made with this app's own engine by
`tools/make_face_test_crowd.py`. Numbers only: no picture is in this repository. When site config `custom_hr_face` ->
`test_crowd` is exactly true, every identification also meets these strangers, as in a company of 3,000 or more:
a stranger that comes out on top would have been the wrong person. Never switch it on for real attendance; the crowd
is also ignored when its templates were made with another model (`model_id`).

The synthetic people resemble each other more than real people do (many near-copies for the same description), so
the crowd measures the margin between real faces and a large crowd, not the accuracy among real staff.
"""
import os
from pathlib import Path

FILE = Path(__file__).with_name('test_crowd') / 'controlface10k-auraface.npz'
CREDIT = 'ControlFace10K by HuMInGameLab, CC BY 4.0 (synthetic people; numbers only)'
_CACHE = {}


def enabled(config):
    """Only on the test deployment: production never meets the strangers, whatever its site config says (P95
    follow-up, 30 November 2026; the deployment sets CLOUD_DEPLOYMENT_TIER from its profile)."""
    return os.environ.get('CLOUD_DEPLOYMENT_TIER') == 'test' and (config or {}).get('test_crowd') is True


def load(path=FILE):
    """(templates as an N x D float32 array of unit rows, model_id), read once."""
    if path not in _CACHE:
        import numpy
        with numpy.load(path, allow_pickle=False) as data:
            templates = data['templates'].astype(numpy.float32)
            model_id = str(data['model_id'])
        templates /= numpy.linalg.norm(templates, axis=1, keepdims=True)
        _CACHE[path] = (templates, model_id)
    return _CACHE[path]


def strangers(probe, model_id, path=FILE):
    """The best score of the probe against the strangers, on every site (P135, owner, 1 December 2026: the margin is
    measured over the next person and over the strangers, as the phone does with strangers.bin, the same 3,336 people).
    Only a number for the margin: no stranger is offered or named. None without numpy or when the model differs."""
    try:
        import numpy
        templates, crowd_model = load(path)
    except Exception:
        return None
    if crowd_model != str(model_id) or templates.shape[1] != len(probe):
        return None
    vector = numpy.asarray(probe, dtype=numpy.float32)
    vector /= numpy.linalg.norm(vector)
    return float((templates @ vector).max())


def closest(probe, model_id, config, path=FILE):
    """(best score, index, crowd size) of the probe against the crowd, or None when the crowd is off or does not fit."""
    if not enabled(config):
        return None
    import numpy
    templates, crowd_model = load(path)
    if crowd_model != str(model_id) or templates.shape[1] != len(probe):
        return None
    vector = numpy.asarray(probe, dtype=numpy.float32)
    vector /= numpy.linalg.norm(vector)
    scores = templates @ vector
    index = int(numpy.argmax(scores))
    return float(scores[index]), index, int(templates.shape[0])
