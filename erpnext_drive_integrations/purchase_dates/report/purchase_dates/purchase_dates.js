// Purchase Dates (P418): the filters.
frappe.query_reports['Purchase Dates'] = {
	filters: [
		{ fieldname: 'from_date', label: __('From'), fieldtype: 'Date', reqd: 1, default: frappe.datetime.month_start() },
		{ fieldname: 'to_date', label: __('To'), fieldtype: 'Date', reqd: 1, default: frappe.datetime.get_today() },
		{ fieldname: 'company', label: __('Company'), fieldtype: 'Link', options: 'Company' },
		{ fieldname: 'by_person', label: __('By person'), fieldtype: 'Check' },
	],
};
