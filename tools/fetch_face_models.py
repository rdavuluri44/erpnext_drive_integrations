#!/usr/bin/env python3
"""Fetch the face models of P95 into a folder, refusing any file whose SHA-256 differs from the pin.

    python3 tools/fetch_face_models.py --output /opt/face-models

Reads `deployment/face-models.json`: sources (YuNet from OpenCV Zoo, AuraFace from Hugging Face, MiniFASNet from a
GitHub release), each file with an exact URL, its checksum and its licence. Runs at ERP add-on image build
(deployment/erp/Dockerfile.addon). A changed or replaced upstream file stops the build; a pin is changed only through
a pull request that repeats the adoption check (register BUILD-11).
"""
import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

PINS = Path(__file__).resolve().parents[1] / 'deployment' / 'face-models.json'


def files(pins):
    return [item for source in pins['sources'] for item in source['files']]


def download(url):
    request = urllib.request.Request(url, headers={'User-Agent': 'fetch-face-models'})
    with urllib.request.urlopen(request, timeout=600) as response:
        return response.read()


def fetch(output, pins=None, get=download):
    pins = pins or json.loads(PINS.read_text(encoding='utf-8'))
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    for item in files(pins):
        data = get(item['url'])
        digest = hashlib.sha256(data).hexdigest()
        if digest != item['sha256']:
            raise RuntimeError(f"{item['url']}: checksum {digest} differs from the pin {item['sha256']}")
        (output / item['target']).write_bytes(data)
    (output / 'model-id').write_text(pins['model_id'] + '\n', encoding='utf-8')
    lines = ['Face models for P95. Checksums: deployment/face-models.json.']
    for source in pins['sources']:
        licences = sorted({f['licence'] for f in source['files']})
        lines.append(f"{source['name']}: {source['repository']} at {source['commit']} ({', '.join(licences)}; "
                     f"files: {', '.join(f['target'] for f in source['files'])}).")
    (output / 'SOURCE').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Fetch the pinned face models (P95).')
    parser.add_argument('--output', required=True)
    parser.add_argument('--pins', default=str(PINS), help='the pin file (inside the image build)')
    args = parser.parse_args()
    try:
        print('face models in ' + str(fetch(args.output, json.loads(Path(args.pins).read_text(encoding='utf-8')))))
    except Exception as error:
        print('face models refused: ' + str(error), file=sys.stderr)
        sys.exit(1)
