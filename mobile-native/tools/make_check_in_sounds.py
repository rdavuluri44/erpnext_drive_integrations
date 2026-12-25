"""Makes the spoken sentences of one's own check-in as small sounds in the app (app/src/main/res/raw/check_in_*.ogg).

A phone without the face files has no Kokoro voice, so the few fixed sentences its check-in camera says are made here
once, with the same voice (Heart), speed and word sounds as `Kokoro.kt` makes them on a phone with the files. No name of
a person is ever among them. Run it again when a sentence changes (tests/test_mobile_native.py then fails):

    uv run --no-project --python 3.12 --with onnxruntime==1.20.1 --with numpy==2.5.5 --with soundfile==0.13.1 \
        mobile-native/tools/make_check_in_sounds.py --models <folder with the voice files>

The voice files are the ones pinned in deployment/face-models.json (Kokoro-82M and misaki, Apache-2.0), checked here by
SHA-256 and never in the repository. Each sound carries its sentence in its TITLE tag, which the tests read.
"""
import argparse
import hashlib
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
CORE = ROOT / 'mobile-native/core/src/main/kotlin/com/example/erp/core'
CAMERA = ROOT / 'mobile-native/app/src/main/kotlin/com/example/erp/app/FaceCamera.kt'
RAW = ROOT / 'mobile-native/app/src/main/res/raw'
FILES = ('kokoro_q8.onnx', 'af_heart.bin', 'us_gold.json', 'us_silver.json', 'kokoro_tokenizer.json')
SPEED = 0.95  # Kokoro.SPEED
RATE = 24_000
VOWELS = 'aeiouAEIOUæɑɐɒɔəɛɜɪʊʌ'


def sentences():
    """Every sentence the check-in camera can say, read from the app's own code, so a changed one is noticed."""
    cues = re.findall(r'^    (?:BLINK|TURN_\w+)\("\w+", "([^"]+)"\),$', (CORE / 'Attendance.kt').read_text(encoding='utf-8'), re.M)
    rule = (CORE / 'PhotoCheck.kt').read_text(encoding='utf-8').split('fun problem(')[1].split('else -> null')[0]
    camera = CAMERA.read_text(encoding='utf-8')
    more = re.search(r'const val ONCE_MORE = "([^"]+)"', camera)[1]
    look = re.search(r'const val LOOK_AT_CAMERA = "([^"]+)"', camera)[1]
    return cues + [more + c for c in cues] + [look] + re.findall(r'-> "([^"]+)"', rule)


def file_name(sentence):
    return 'check_in_' + re.sub(r'[^a-z]+', '_', sentence.lower()).strip('_') + '.ogg'


def main():
    import numpy as np
    import onnxruntime
    import soundfile

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--models', required=True, type=pathlib.Path)
    models = parser.parse_args().models
    pins = {f['target']: f['sha256'] for s in json.loads((ROOT / 'deployment/face-models.json').read_text(encoding='utf-8'))['phone_sources']
            for f in s['files']}
    data = {}
    for name in FILES:
        data[name] = (models / name).read_bytes()
        if hashlib.sha256(data[name]).hexdigest() != pins[name]:
            raise SystemExit(f'{name} is not the pinned voice file')

    words = {}
    for name in ('us_gold.json', 'us_silver.json'):  # gold before silver, as Kokoro.load
        for key, entry in json.loads(data[name]).items():
            sound = entry if isinstance(entry, str) else entry.get('DEFAULT') or next((v for v in entry.values() if v), '')
            if sound:
                words.setdefault(key, sound)
    vocab = {k: v for k, v in json.loads(data['kokoro_tokenizer.json'])['model']['vocab'].items() if len(k) == 1}
    style = np.frombuffer(data['af_heart.bin'], dtype='<f4').reshape(-1, 256)
    session = onnxruntime.InferenceSession(data['kokoro_q8.onnx'], providers=['CPUExecutionProvider'])

    def lookup(word):
        low = word.lower()
        return words.get(word) or words.get(low) or words.get(low.capitalize())

    def sounds(text):  # Kokoro.sounds, without the names
        tokens = re.findall(r"[A-Za-z']+|[;:,.!?]", text)
        out = ''
        for i, token in enumerate(tokens):
            if token in ';:,.!?':
                out += token
                continue
            if token.lower() == 'a':
                sound = 'ɐ'
            elif token.lower() == 'the':
                after = (lookup(tokens[i + 1]) or '').lstrip('ˈˌ') if i + 1 < len(tokens) else ''
                sound = 'ði' if after[:1] and after[0] in VOWELS else 'ðə'
            else:
                sound = lookup(token)
            if not sound:
                raise SystemExit(f'"{token}" is not in the word sounds')
            out += (' ' if out else '') + sound
        return out.strip()

    for old in RAW.glob('check_in_*.ogg'):
        old.unlink()
    total = 0
    for sentence in sentences():
        ids = [vocab[c] for c in sounds(sentence)]  # a sound Kokoro does not know stops here
        audio = session.run(None, {'input_ids': np.array([[0, *ids, 0]], dtype=np.int64),
                                   'style': style[min(len(ids), len(style) - 1)][None],
                                   'speed': np.array([SPEED], dtype=np.float32)})[0].reshape(-1)
        path = RAW / file_name(sentence)
        with soundfile.SoundFile(path, 'w', RATE, 1, format='OGG', subtype='VORBIS') as out:
            out.title = sentence
            out.write(audio)
        total += path.stat().st_size
        print(f'{path.name}  {len(audio) / RATE:.2f} s  {path.stat().st_size} bytes  "{sentence}"')
    print(f'{total} bytes together')


if __name__ == '__main__':
    main()
