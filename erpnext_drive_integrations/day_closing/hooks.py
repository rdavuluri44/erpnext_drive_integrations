"""The day closing of papers (P417) hook fragment."""
from erpnext_drive_integrations.day_closing import rules

S = 'erpnext_drive_integrations.day_closing.service.'
after_install = 'erpnext_drive_integrations.day_closing.setup.install'
after_migrate = 'erpnext_drive_integrations.day_closing.setup.install'
doc_events = {kind.name: {'validate': S + 'check', 'before_cancel': S + 'cancelled'} for kind in rules.LIMITED}
permission_query_conditions = {rules.PAPER: S + 'query'}
has_permission = {rules.PAPER: S + 'has_permission'}
scheduler_events = {'cron': {'*/15 * * * *': [S + 'run']}}
# A row never keeps somebody from deleting the draft it names.
ignore_links_on_delete = [rules.PAPER]
