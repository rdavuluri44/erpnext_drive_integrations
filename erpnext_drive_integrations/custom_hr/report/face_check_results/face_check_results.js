// P355: the results of the online face checks, for the admin and the HR Head. Read only; never a score.
frappe.query_reports['Face Check Results'] = {
  filters: [
    {fieldname: 'view', label: __('Show'), fieldtype: 'Select', options: 'Counts\nFailed checks', default: 'Counts', reqd: 1},
    {fieldname: 'from_date', label: __('From'), fieldtype: 'Date', default: frappe.datetime.add_days(frappe.datetime.get_today(), -6), reqd: 1},
    {fieldname: 'to_date', label: __('To'), fieldtype: 'Date', default: frappe.datetime.get_today(), reqd: 1},
    {fieldname: 'site', label: __('Site'), fieldtype: 'Link', options: 'Field Site'},
  ],
};
