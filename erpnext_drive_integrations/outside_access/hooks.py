"""Reading for people from outside (P409): hook fragment. The app's root hooks.py loads it always, whatever features a site switches off:
the door that keeps such an account to its few calls must never be missing while the account exists."""
# door.py asks guards.py, and keeps a fault there from stopping the company.
G = 'erpnext_drive_integrations.outside_access.door.'
S = 'erpnext_drive_integrations.outside_access.service.'

# The door itself, door.request, is called by custom_hr.administrators.check_request, the last check of who is calling: it runs after every hook
# that signs somebody in. It changes nothing for the phone app, so the list of checks the app's contract counts stays as it is.
before_job = [G + 'job']
# '*': every kind of record, today's and later ones (Frappe asks these beside the ones of the kind itself).
has_permission = {'*': G + 'may'}
permission_query_conditions = {'*': G + 'rows'}
doc_events = {
    '*': {event: G + 'document' for event in ('before_insert', 'validate', 'before_submit', 'before_cancel', 'before_update_after_submit', 'before_rename',
                                              'before_change', 'on_trash')},
    'User': {event: G + 'account' for event in ('validate', 'before_rename', 'on_trash')},
    'Employee': {'validate': G + 'employee'},
}
scheduler_events = {'cron': {'* * * * *': [S + 'tick']}, 'hourly': [S + 'compare'], 'daily': [S + 'soon']}
admin_record_told = [S + 'report_lines']
# Behind the link of the mail (www/outside_start; its secret is in the address's fragment), the first time on a computer of ours, and their one page.
# Frappe finds a page by the name of its file, and these are written with another sign than the address.
website_route_rules = [{'from_route': f'/{name}', 'to_route': name.replace('-', '_')} for name in ('outside-start', 'outside-office', 'outside-read')]
after_install = [S + 'setup']
after_migrate = [S + 'setup']
