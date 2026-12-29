"""The Desk's box "Shortcuts": portal/shortcuts.json is the one list of the keys, by application (owner, 28 December 2026).

A line: `keys` the combinations as a person reads them (more than one: either of them), `does` the text, `on` where it works (`windows`, `thin`, `browser`: a plain browser on a
computer), `code` the names the source uses for it, `needs` for a client of `on` a word of its list `can` without which the line is not shown there: `{"thin": "keys-1229"}`. A
client that `needs` does not name shows the line always.
`waiting`: lines whose texts are agreed and whose key has not been pressed in the real application yet, each with the reason. No page gets them; a line that worked moves to its `app`.
`unlisted`: keys the code handles and no line shows, each with its reason. tests/test_desk_shortcuts.py fails for a key in neither.
"""
import json
from pathlib import Path

LIST = Path(__file__).with_name('shortcuts.json')


def for_desk():
    """The list for the Desk page, without the names in the source; [] when it cannot be read (the Desk still opens)."""
    try:
        apps = json.loads(LIST.read_text(encoding='utf-8'))['apps']
        return [{'name': app['name'], 'keys': [{k: v for k, v in line.items() if k != 'code'} for line in app['keys']]} for app in apps]
    except (OSError, ValueError, KeyError):
        return []
