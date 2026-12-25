"""The products whose updates are approved on a phone (P198): one table of facts. Everything that differs between them stands
here and nowhere else. Each has its own builds, its own list of phones that count and its own chain, so an approval for one is
never one for the other. No Frappe here. Written with AI assistance (Claude).
"""
import re
from dataclasses import dataclass

THIN_CLIENT_NAME = 'thinclient'     # CONTRACT.md, section 11: always this, and no Windows client may be called so


@dataclass(frozen=True)
class Product:
    key: str                # as the calls and the records name it
    called: str             # in the Activity Log
    label: str              # the phone's heading
    on: bool                # off: every call refuses it, and nothing is published
    name: str | None        # `product` in the lists; None: the deployment's own, from its config.json
    package: re.Pattern     # the package's file name
    size_max: int           # bytes
    fields: frozenset       # the optional fields its readers can carry out
    place: str              # where its readers find the approved list

    def takes_name(self, name):
        if self.name:
            return name == self.name
        return isinstance(name, str) and name.lower() != THIN_CLIENT_NAME


WINDOWS = Product(
    key='windows', called='the Windows client', label='Updates of the Windows client', on=True, name=None,
    package=re.compile(r'[a-z0-9][a-z0-9._-]{0,80}\.zip'), size_max=2 ** 30,     # as in Go: list.go
    fields=frozenset({'too_old_after', 'paused', 'paused_below'}),
    place='update_url in config.json; the update server copies desktop_updates.api.published?product=windows')

# The facts are those of the thin client's reader (25 December 2026). It refuses a list with a last day or a pause, so none is
# made here. Off until the owner decides that the thin client's image checks the phone's approval.
THIN_CLIENT = Product(
    key='thinclient', called='the thin client', label='Updates of the thin client', on=False, name=THIN_CLIENT_NAME,
    package=re.compile(r'latest\.json'), size_max=65536, fields=frozenset(),
    place='latest.list in the folder of its update_url, beside latest.json and latest.json.sig; from desktop_updates.api.published?product=thinclient')

ALL = {product.key: product for product in (WINDOWS, THIN_CLIENT)}
