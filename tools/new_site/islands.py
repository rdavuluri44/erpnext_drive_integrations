"""The islands (Frappe's word for a piece of a page built with Vue) that the apps of a bench build, read from their source.

Frappe knows an island by its line in `assets/assets.json`, which only a build writes. This trial builds no pages, and since ERPNext 16.64 and
Frappe HR 16.62 a form names such a piece (Employee, Project): without its line Frappe refuses every change to that form. So the lines are made
from the files a build reads. Frappe's own check stays on: a name no app builds is refused here too. Whether the build itself works is not seen
here; tools/verify_erp_assets.py asks that of a real image. Written with AI assistance (Claude).
"""
import re
from pathlib import Path


def _built(script):
    """What one build script hands to Frappe's `buildIslands`, or nothing when it is another kind of script."""
    text = script.read_text(encoding='utf-8')
    if 'buildIslands({' not in text:
        return {}
    call = text[text.index('buildIslands({'):]
    app = re.search(r'''\bapp:\s*['"]([\w.-]+)['"]''', call)
    entries = re.search(r'\bentries:\s*\{([^}]*)\}', call)
    names = re.findall(r'''['"]([\w.-]+)['"]\s*:''', entries.group(1)) if entries else []
    if not app or not names:
        raise SystemExit(f'STOPPED: the islands of {script} cannot be read; it is written in another way now')
    return {f'{name}.island.js': f'/assets/{app.group(1)}/dist/island/{name}.js' for name in names}


def listed(apps):
    """The lines of assets.json for the apps in this folder."""
    apps = Path(apps)
    lines = {f'{part.relative_to(apps).parts[0]}.page.{part.parent.name.replace("_", "-")}.island.js': f'/assets/frappe/dist/js/{part.name}'
             for part in apps.glob('*/*/*/page/*/*.island.js')}
    for pattern in ('*/*/build*.js', '*/*/build*.mjs'):
        for script in sorted(apps.glob(pattern)):
            lines.update(_built(script))
    return lines
