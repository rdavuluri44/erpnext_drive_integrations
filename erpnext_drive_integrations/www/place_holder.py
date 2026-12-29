import re

import frappe
from frappe.boot import get_app_data
from frappe.utils.oauth import get_oauth2_authorize_url

no_cache = 1


def chat_address(value):
    """The chat screen's address from the site settings as the Desk opens it: https, a host name, ending in "/".

    A missing slash at the end is added, and the host name is taken in any case (owner, 15 December 2026: a missing
    slash must not hide an application); anything else (another scheme, a path, a port) gives None: no entry."""
    if not isinstance(value, str):
        return None
    found = re.fullmatch(r'https://([A-Za-z0-9.-]+)/?', value.strip())
    return 'https://' + found.group(1).lower() + '/' if found else None


def get_context(context):
    if frappe.session.user == 'Guest':
        frappe.local.response['type'] = 'redirect'
        # P172: a computer signed out because its person signed in on another one shows the sign-in page with the
        # agreed line, until the next sign-in there. A thin client whose kiosk started again (a new browser) opens the
        # Desk with `signed_out=other-computer` (thinclient-browser); that sets the mark here.
        from erpnext_drive_integrations.portal import sso
        if frappe.form_dict.get(sso.ELSEWHERE_PARAM) == sso.ELSEWHERE_VALUE:
            sso.note_signed_out_elsewhere()
        if sso.enabled() and sso.signed_out_elsewhere():
            frappe.local.response['location'] = sso.signin_page()
            raise frappe.Redirect
        # P219: a thin client's mark (?thinclient=1) survives the sign-in, so the Desk sees it on its first start; so does ?thinclient=0.
        frappe.local.response['location'] = sso.with_way(get_oauth2_authorize_url('authentik', sso.desk_page()))
        raise frappe.Redirect
    fullname = frappe.utils.get_fullname() or frappe.session.user
    parts = fullname.split()
    company = frappe.defaults.get_user_default('Company') or frappe.db.get_single_value('Global Defaults', 'default_company')
    # Each site's own look (owner rule, 21 November 2026: production and test have separate asset sets).
    # Without these site settings the page is exactly production's.
    context.entity_name = '' if frappe.conf.get('cloud_portal_hide_entity_name') else (company or 'Applications')
    height = frappe.conf.get('cloud_portal_logo_height')
    context.portal_logo_height = int(height) if isinstance(height, int) and 40 <= height <= 100 else 0
    context.portal_clean_root = bool(frappe.conf.get('cloud_portal_clean_root_address'))
    position = frappe.conf.get('cloud_portal_logo_position') or {}
    ok = isinstance(position, dict) and all(isinstance(position.get(k), int) and 0 <= position[k] <= 80 for k in ('top', 'left'))
    context.portal_logo_position = {'top': position['top'], 'left': position['left']} if ok else None
    context.entity_logo = '/assets/erpnext_drive_integrations/company-logo-approved-v6.svg'
    context.user_name = fullname
    context.user_login = frappe.session.user
    # The colour theme this person chose (kept on the server, so it is there on another computer too).
    from erpnext_drive_integrations.portal import colours
    context.desk_colour = colours.of(frappe.session.user)
    context.desk_colours = colours.NAMES
    from erpnext_drive_integrations.portal import test_refresh
    context.test_refresh_enabled = test_refresh.enabled()
    context.test_refresh_can_request = test_refresh.can_request()
    if context.test_refresh_enabled:
        from frappe.sessions import get_csrf_token
        context.test_refresh_csrf = get_csrf_token()
    context.user_short = ''.join(p[0] for p in (parts[:1] + parts[-1:] if len(parts) > 1 else parts[:1])).upper()
    fallback = {'erpnext': '/desk/setup/home', 'hrms': '/desk/hr-setup', 'frappe': '/desk/build', 'onboarding': '/desk/onboarding/vendor-onboarding'}
    apps = []
    for app in sorted(get_app_data(), key=lambda x: x.get('sequence_id', 500)):
        if not app.get('on_apps_screen'):
            continue
        name = app['app_name']
        route = fallback.get(name) or app.get('app_route') or app.get('desk_route')
        if not route or name in ('cloud_integration', 'place_holder', 'suite'):
            continue
        logo = app.get('app_logo_url') or ''
        if isinstance(logo, list):
            logo = logo[0] if logo else ''
        if route.startswith('/desk/'):
            route += ('&' if '?' in route else '?') + 'uf_entry=' + name  # which app was entered (module-header)
        apps.append({'id': name, 'name': app.get('app_title') or name, 'url': route, 'logo': logo})
    apps.extend([
        {'id': 'drive', 'name': 'Drive', 'url': 'https://drive.example.com/files/spaces/projects', 'logo': '/assets/erpnext_drive_integrations/app-logos/external-office.svg'},
        {'id': 'mail', 'name': 'Mail', 'url': 'https://mail.example.com/mail/folder/inbox', 'logo': '/assets/erpnext_drive_integrations/app-logos/external-mail.svg'},
        {'id': 'dms', 'name': 'DMS', 'url': 'https://dms.example.com/', 'logo': '/assets/erpnext_drive_integrations/app-logos/external-dms.svg'},
    ])
    # The chat screen (P73) is one more application inside the Desk (P111); the proxy lets its sign-in pages
    # show there. Listed only where the site names its address.
    chat = chat_address(frappe.conf.get('cloud_chat_web_url'))
    if chat:
        # P140: chat has calls, so its frame may use the camera, the microphone and screen sharing (the browser
        # still asks the person first); no other application's frame may.
        apps.append({'id': 'chat', 'name': 'Chat', 'url': chat, 'calls': True,
                     'logo': '/assets/erpnext_drive_integrations/app-logos/external-chat.svg'})

    # Cameras (P87): only on sites with camera settings, only for people who may watch.
    from erpnext_drive_integrations.cameras import desk as cameras_desk
    apps.extend(cameras_desk.entries())
    # Admin (P196) with its tabs (P369 step 1): Admin, Alerts, Devices (P196) and Thin clients (the waiting thin clients
    # of P234, the session log of P236, LocalSend transfers of P311) and Websites (P374), each tab for those its page lets in; the icon
    # shows when the person may open at least one tab.
    from erpnext_drive_integrations.admin_board import desk as admin_desk
    apps.extend(admin_desk.entries())
    # P189: each application only for the roles the admin named in Desk App Access (no row: everyone).
    from erpnext_drive_integrations.portal import app_access
    context.portal_apps = app_access.visible(apps)
    boxes = None
    # P294: a person the ERP knows has no mailbox gets "You don't have a mailbox yet. Ask your administrator." in Mail
    # instead of webmail (whose sign-in would end on the sign-in service's error page). Not known: webmail as before.
    if any(app.get('id') == 'mail' for app in context.portal_apps):
        from erpnext_drive_integrations.custom_hr import mail_reach
        from erpnext_drive_integrations.portal import no_mailbox
        try:
            boxes = mail_reach.reach(frappe.session.user)
        except Exception:  # noqa: BLE001 - a wrong mail setting never stops the Desk; Mail then opens webmail
            frappe.log_error(title='The Desk could not tell whether this person has a mailbox')
            boxes = None
        context.portal_apps = no_mailbox.apply(context.portal_apps, boxes)
    # P198 (29 December 2026): the names this person has in the other applications; the Desk compares them with the account an
    # application says it is signed in as. Not known: left out, and nothing is compared.
    from erpnext_drive_integrations.custom_hr import app_start, mail_reach
    from erpnext_drive_integrations.portal import own_accounts, signin_name
    try:
        me = frappe.session.user
        context.own_accounts = own_accounts.names(signin_name.signin_user(me), mail_reach.login_of(me) if boxes else None, boxes,
                                                  app_start.chat_name(me).get('chat_name'), frappe.db.get_value('User', me, 'email'))
    except Exception:  # noqa: BLE001 - the Desk always opens
        frappe.log_error(title="The Desk could not read the person's names in the applications")
        context.own_accounts = {}
    # P198, third build: the administrators' own commands for the command box (page "Commands"), only those of this
    # person's roles and applications. Without them the Desk still opens (before migrate, or when they cannot be read).
    from erpnext_drive_integrations.portal import commands as desk_commands
    try:
        context.desk_commands = desk_commands.for_desk(context.portal_apps)
    except Exception:  # noqa: BLE001
        context.desk_commands = []
    # P219: the Web app on thin clients. The page shows its button only in a browser the thin client marked; who may
    # use it is set in Desk App Access (application Web), and its settings come with it.
    from erpnext_drive_integrations.portal import web_app
    context.screen_name = web_app.name_for_desk(web_app.person_on_screen(frappe.session.user, fullname))
    context.web_app = web_app.for_desk(bool(app_access.visible([{'id': 'web'}])))
    # The box "Shortcuts", from the one list.
    from erpnext_drive_integrations.portal import shortcuts
    context.shortcuts = shortcuts.for_desk()
    # P277: how many files the Desk keeps open at once (Desk File Tab Settings, default 4, 2 to 12).
    from erpnext_drive_integrations.portal import file_tabs
    context.file_tabs = file_tabs.settings()
    # The site's locale (Desk Web Settings, default India; owner, 22 December 2026): the office editor's region, told to
    # Drive with the look message and handed by Drive to the editor's start page.
    from erpnext_drive_integrations.portal import site_locale
    context.locale = site_locale.for_desk()
    # P236: on a thin client the page asks for a session ticket (Work or Personal) for the person signed in; the call
    # changes something, so it carries this session's CSRF token.
    from frappe.sessions import get_csrf_token
    from erpnext_drive_integrations.thinclient_sessions import ticket_proof
    context.thinclient_sessions = {'user': frappe.session.user, 'csrf': get_csrf_token(),
                                   'proof': ticket_proof.mode() != 'off'}   # P394
    # P181: files sent in Chat go to Drive. Chat cannot reach this site itself, so the Desk's page sends them; without the
    # feature nothing is told to Chat, and it sends them as before.
    on = chat and (frappe.conf.get('cloud_features') or {}).get('file_links') is True
    context.chat_files = {'on': True, 'most_mb': int(frappe.db.get_single_value('File Link Settings', 'chat_upload_mb') or 25)} if on else {}
    # P369 step 1: "Open in its own window" (PCs) opens this page again with ?own_window=1 and the file after the #: the
    # Desk then shows only Drive's page for that file, without the Desk bar, the tab row or the Inbox.
    context.own_window = frappe.form_dict.get('own_window') == '1'
    # About (P111): our application under the name the business system installs it, with the version it carries.
    import erpnext_drive_integrations as ours
    context.app_name = 'erpnext_drive_integrations'
    context.app_version = getattr(ours, '__version__', '')
    context.app_repository = getattr(ours, '__repository__', '')
    context.logout_url = '/api/method/erpnext_drive_integrations.portal.sso.finish_logout'
    return context
