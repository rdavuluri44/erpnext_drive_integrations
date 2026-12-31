"""The private copy of an unsaved form (docs/guides/desk-portal.md). What deletes copies is in the app's own hooks.py, outside the switch `form_copy`."""
app_include_js = ['/assets/erpnext_drive_integrations/form-copy.js?v=20261231-4']
# A save that arrived ends its copy, also when the answer never reached the page.
_saved = 'erpnext_drive_integrations.form_copy.service.saved'
doc_events = {'*': {'on_update': _saved, 'on_update_after_submit': _saved}}
