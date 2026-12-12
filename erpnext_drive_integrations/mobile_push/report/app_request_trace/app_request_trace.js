// TR-1: the admin's trace of the phone app's requests (portal/trace.py). Read only.
frappe.query_reports['App Request Trace'] = {
  filters: [
    {fieldname: 'user', label: __('Person'), fieldtype: 'Link', options: 'User'},
    {fieldname: 'phone', label: __("That person's phone sign-ins (a phone)"), fieldtype: 'Link', options: 'Field Face Phone'},
    {fieldname: 'device', label: __('Device kind'), fieldtype: 'Select', options: '\nphone\ntablet\nqr\napple'},
    {fieldname: 'limit', label: __('Rows'), fieldtype: 'Int', default: 50},
  ],
};
