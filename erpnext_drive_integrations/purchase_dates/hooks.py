"""The four dates of a purchase (P418): hook fragment. Loaded unless `cloud_features.purchase_dates` is false; without it ERPNext counts as
it does by itself. The two steps at the gate have their own tick in Purchase Date Settings."""
R = 'erpnext_drive_integrations.purchase_dates.receipt.'
B = 'erpnext_drive_integrations.purchase_dates.bill.'

doc_events = {
    'Purchase Receipt': {'before_insert': R + 'first_entry', 'before_validate': R + 'keep', 'before_submit': R + 'accept'},
    'Purchase Invoice': {'before_insert': B + 'first_save', 'before_validate': B + 'count'},
}
extend_doctype_class = {'Purchase Receipt': R + 'SetsRejectedApart', 'Purchase Invoice': B + 'CountsFromArrival'}
after_install = ['erpnext_drive_integrations.purchase_dates.setup.setup']
after_migrate = ['erpnext_drive_integrations.purchase_dates.setup.setup']
