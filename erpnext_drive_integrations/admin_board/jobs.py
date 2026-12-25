"""The admin console's map: eight groups and where each admin job is done. No Frappe here; unit-tested.

One table (`GROUPS`). `where` says how a job is done today: `console` (a view of the console), `page` (another page of
ours), `desk` (a list or settings record in the Desk), `key_phone` (only in the app, with the admin's key phone: no
link), `not_ready` (not built: no link). A link is given only when this person may open it (`job_map`). The words are the
app's own for the same job (mobile-native `AdminConsole.kt`), except the notes that say what the computer shows.

The settings records that `custom_hr.admin_phone.pages` reads are never linked in the Desk: a setting is changed with
the key phone (P364), so `role_modules` says where it is and gives no link."""
CONSOLE, PAGE, DESK, KEY_PHONE, NOT_READY = 'console', 'page', 'desk', 'key_phone', 'not_ready'
ON_PHONE = 'Only on your key phone'


def desk_url(doctype):
    """The list (or settings record) of a DocType in the Desk, as `notifications.rules.desk_path` writes it."""
    return '/desk/' + doctype.lower().replace(' ', '-')


def _job(id, title, note, where, url=None, doctype=None, badge=None):
    return {'id': id, 'title': title, 'note': note, 'where': where, 'url': desk_url(doctype) if doctype else url,
            'doctype': doctype, 'badge': badge or (ON_PHONE if where == KEY_PHONE else None)}


GROUPS = (
    ('people', 'People and roles', 'Roles, accounts, access requests, teams', (
        _job('people', 'People and roles', 'See who has which role, and whose account is on.', CONSOLE,
             '/admin-console#/people'),
        _job('people_change', 'Change a role or an account', 'Give or take a role, switch an account off or on.',
             KEY_PHONE),
        _job('block', 'Block this person now', 'Stops their phone and ends all their sign-ins.', KEY_PHONE),
        _job('access', 'Access requests', 'New people and new phones waiting for a check or an approval.', KEY_PHONE),
        _job('teams', 'Teams', "A worker's first team, or a change of team.", KEY_PHONE),
        _job('role_modules', 'What each role sees: parts of the app',
             'The table of roles in Phone App Settings, in the Desk.', DESK),
        _job('role_cards', 'What each role sees: Cockpit cards', 'The Cockpit cards of each role.', DESK,
             doctype='Cockpit Settings'),
    )),
    ('sites', 'Sites and zones', 'Sites, shifts, zones, office computers', (
        _job('sites', 'Site setup', "A site's project, shifts, people and machines.", DESK, doctype='Field Site'),
        _job('zones', 'Site zones', 'Where a check-in counts as at the site.', KEY_PHONE),
        _job('office_computers', 'Office computers: who used them', 'The sessions on the shared computers.', PAGE,
             '/thin-client-sessions'),
        _job('office_computer_rules', 'Office computers: rules', 'Personal use and its hours, for each site.', DESK,
             doctype='Thin Client Profile Settings'),
    )),
    ('approvals', 'Approvals', 'Who approves what, attendance problems', (
        _job('approval_rules', 'Approval rules', 'Who approves what.', CONSOLE,
             '/admin-console#/settings/approvals'),
        _job('exceptions', 'Attendance problems', 'Rejected days, and days marked by hand or without a location.',
             DESK, doctype='Field Attendance Exception'),
        _job('presence', 'Away-day incidents', 'People away who used the app that day.', KEY_PHONE),
        _job('delegation', 'Handing over approvals',
             'Handing your approvals to someone while you are on leave is not ready yet.', NOT_READY,
             badge='Coming soon'),
    )),
    ('phones', 'Phones and sign-ins', 'Face phones, other devices, receivers', (
        _job('face_phones', 'Phones', "Phones that hold workers' faces: remove or lift.", KEY_PHONE),
        _job('sessions', 'Sign out other devices', 'Your other sign-ins, and a tablet to allow again.', KEY_PHONE),
        _job('receivers', 'Number-check receivers', 'Phones set up for number checks.', DESK,
             doctype='Number Check Receiver'),
        _job('sticks', 'Office computer sticks waiting', 'Approve or refuse a stick that shows a code.', PAGE,
             '/thinclient-approvals'),
        _job('network', 'Company network devices', 'Computers and sticks that may join the company network.', PAGE,
             '/private-network'),
    )),
    ('faces', 'Faces', 'Registering, checking, face settings', (
        _job('faces', 'Faces of the team', 'Register the faces of the workers, with their consent.', KEY_PHONE),
        _job('face_checks', 'Faces to check', 'New faces and team photos to confirm.', KEY_PHONE),
        _job('face_settings', 'Face check settings', 'How strict the face check is, and its limits.', CONSOLE,
             '/admin-console#/settings/faces'),
    )),
    ('settings', 'Settings', 'Every setting of the app, by topic', (
        _job('settings', 'All settings', 'Search a setting and see its value.', CONSOLE, '/admin-console#/settings'),
        _job('setting_change', 'Change a setting', 'Start it here, then confirm it on your key phone.', PAGE,
             '/admin-computer'),
    )),
    ('alerts', 'Alerts and support', 'Alerts, data trace, help for a phone', (
        _job('admin_alerts', 'Problems for the admin', 'What the company system reports to the admin.', PAGE,
             '/admin-alerts'),
        _job('phone_alerts', 'Alerts', 'Whether alerts reach this phone, and a test.', KEY_PHONE),
        _job('trace', 'Data trace', "What the app's latest requests got.", DESK, doctype='App Request Trace'),
        _job('person_phone', "A person's phone", "Why someone's phone does not work.", NOT_READY,
             badge='Not ready yet'),
        _job('screen_help', 'Screen help', "See a person's app screen to help them. Not ready yet.", NOT_READY,
             badge='Waiting for the owner'),
    )),
    ('history', 'History', 'Who changed what, when and why', (
        _job('history', 'Change history', 'Who changed what, when and why.', CONSOLE, '/admin-console#/history'),
    )),
)


def job_map(may_open):
    """The groups with their jobs. `may_open(job)` says whether this person may open the job's link; it is asked only for
    a job that has one. A job that may not be opened stays on the map, without a link."""
    keep = ('id', 'title', 'note', 'where', 'badge')
    return [{'id': group, 'title': title, 'subtitle': subtitle,
             'jobs': [dict({key: job[key] for key in keep}, url=job['url'] if job['url'] and may_open(job) else None)
                      for job in jobs]} for group, title, subtitle, jobs in GROUPS]
