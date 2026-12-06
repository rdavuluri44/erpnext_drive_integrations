// Phone Sign-up Request (P82): the admin's two steps in the Desk. The project manager confirms the identity in the
// phone app, with the person and their phone in front of them; the server checks every rule again.
function signupArgs(frm, more) {
	return Object.assign({ name: frm.doc.name, version: frm.doc.modified, request_id: frappe.utils.get_random(32) }, more);
}

function signupApprove(frm) {
	frappe.confirm(__('Make a single-use invitation for this person\'s phone?'), () => frappe.call({
		method: 'erpnext_drive_integrations.phone_app.mobile_signup.approve',
		args: signupArgs(frm, {}),
		freeze: true,
	}).then(() => frm.reload_doc()));
}

function signupRefuse(frm) {
	frappe.prompt({ fieldname: 'reason', fieldtype: 'Small Text', label: __('Why'), reqd: 1 }, (values) => frappe.call({
		method: 'erpnext_drive_integrations.phone_app.mobile_signup.refuse',
		args: signupArgs(frm, { reason: values.reason }),
		freeze: true,
	}).then(() => frm.reload_doc()), __('Refuse the sign-up'));
}

frappe.ui.form.on('Phone Sign-up Request', {
	refresh(frm) {
		if (!['Pending identity', 'Identity confirmed', 'Approved'].includes(frm.doc.state)) return;
		frappe.call({
			method: 'erpnext_drive_integrations.phone_app.mobile_signup.detail',
			args: { name: frm.doc.name },
			type: 'GET',
		}).then((r) => {
			const actions = (r.message && r.message.actions) || [];
			if (actions.includes('approve')) {
				frm.add_custom_button(frm.doc.state === 'Approved' ? __('Approve again (new link)') : __('Approve'),
					() => signupApprove(frm));
			}
			if (actions.includes('refuse')) frm.add_custom_button(__('Refuse'), () => signupRefuse(frm));
		});
	},
});
