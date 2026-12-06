// P184: the admin sees the test message to send to a receiver that is not confirmed yet.
frappe.ui.form.on('Number Check Receiver', {
  refresh(frm) {
    if (frm.is_new() || frm.doc.state === 'Confirmed' || !frm.doc.enabled) return;
    frm.add_custom_button(__('Show the test message'), () => {
      frappe.call({
        method: 'erpnext_drive_integrations.phone_app.api.number_check_receiver_test',
        args: { receiver: frm.doc.name },
        callback: (r) => {
          const m = (r && r.message) || {};
          frappe.msgprint({
            title: __('Send this SMS from any phone'),
            message: __('To: {0}', [frappe.utils.escape_html(m.to || '')]) + '<br><br><code>'
              + frappe.utils.escape_html(m.text || '') + '</code><br><br>'
              + __('When this phone hands it over, the receiver shows Confirmed. Reload to see it.'),
          });
        },
      });
    });
  },
});
