"""The thin clients' entries in the Desk's application menu. P374: "Websites", the list of outside websites, only for System Manager.

"Thin client sessions" (P236) and "LocalSend transfers" (P311) moved under Admin on 24 December 2026 (P369 step 1, the
agreed screens, table C): they are the sections Sessions and LocalSend transfers of the Admin tab "Thin clients"
(`admin_board/desk.py`), each with its rule as before (the session log's readers; System Manager)."""
from erpnext_drive_integrations.thinclient_sessions import web_sites_api

LOGO = '/assets/erpnext_drive_integrations/app-logos/external-devices.svg'


def entries():
    out = []
    try:
        if web_sites_api.may_manage():
            out.append({'id': 'thin-client-web-sites', 'name': 'Websites',
                        'url': '/thin-client-web-sites', 'logo': LOGO})
    except Exception:  # noqa: BLE001 - the doctype is not installed yet (before migrate)
        return out
    return out
