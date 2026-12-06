/* P183 (owner, 4 December 2026): "Sent to your phone". When a Desk action (Approve, Submit, Pay) on a computer or tablet
   is refused with the code `sent_to_phone`, the server has already sent the item to the person's phone. This shows the
   panel: what to do, the state asked of `phone_request_status` every few seconds while it is open, "Send again" and
   "Cancel". When the decision is made on the phone the panel closes and the document is reloaded.
   It decides nothing and holds no list of documents: the document comes from the refusal itself (`phone_request`).
   All texts go through __(). */
(() => {
  'use strict';
  if (window.__ufPhoneRequest) return;
  window.__ufPhoneRequest = true;
  const BASE = 'erpnext_drive_integrations.custom_hr.api.';
  const POLL_MS = 5000;
  const open = {};

  const api = (method, args, type) => new Promise((resolve, reject) => {
    frappe.call({
      method: BASE + method, args, type: type || 'GET', freeze: false, silent: true,
      callback: (r) => resolve((r && r.message) || {}),
      error: (xhr) => reject(xhr),
    });
  });

  // The server's own sentence from a refused call, shown plainly in the panel (never a second pop-up).
  const sentence = (xhr) => {
    try {
      const all = JSON.parse((xhr.responseJSON || {})._server_messages || '[]');
      if (all.length) return JSON.parse(all[0]).message || '';
    } catch (e) { /* fall through */ }
    return __('Something went wrong. Try again in a moment.');
  };

  const STATES = {
    waiting: () => __('Waiting for you to decide on your phone.'),
    done: () => __('Done. Reloading.'),
    cancelled: () => __('Cancelled. Nothing was decided.'),
    expired: () => __('Expired. The item still waits in your Inbox.'),
    none: () => __('Nothing is waiting on your phone for this.'),
  };

  function reload(doctype, name) {
    const form = window.cur_frm;
    if (form && form.doctype === doctype && form.docname === name) form.reload_doc();
    else if (window.cur_list && window.cur_list.doctype === doctype) window.cur_list.refresh();
  }

  function show(doctype, name) {
    const key = doctype + '\n' + name;
    if (open[key]) return;
    let timer = null;
    let closed = false;
    const dialog = new frappe.ui.Dialog({
      title: __('Sent to your phone'),
      fields: [{ fieldtype: 'HTML', fieldname: 'body' }],
      primary_action_label: __('Send again'),
      secondary_action_label: __('Cancel'),
      on_hide: () => { closed = true; clearTimeout(timer); delete open[key]; },
    });
    open[key] = dialog;
    const body = dialog.fields_dict.body.$wrapper;
    body.html('<p class="uf-pr-intro"></p><p class="uf-pr-state text-muted"></p><p class="uf-pr-note"></p>');
    body.find('.uf-pr-intro').text(__('Open the app on your phone and decide there, with your fingerprint. {0} {1}',
      [__(doctype), name]));
    const stateLine = body.find('.uf-pr-state');
    const note = body.find('.uf-pr-note');
    const buttons = () => [dialog.get_primary_btn(), dialog.get_secondary_btn()];
    const settle = (state) => {
      stateLine.text((STATES[state] || STATES.none)());
      const waiting = state === 'waiting';
      buttons().forEach((b) => b && b.prop('disabled', !waiting));
      if (state === 'done') {
        dialog.hide();
        reload(doctype, name);
      }
      return waiting;
    };
    const poll = async () => {
      if (closed) return;
      let waiting = false;
      try {
        const s = await api('phone_request_status', { doctype, name });
        waiting = settle(s.state);
      } catch (e) { waiting = true; /* a failed poll is asked again */ }
      if (waiting && !closed) timer = setTimeout(poll, POLL_MS);
    };
    dialog.set_primary_action(__('Send again'), async () => {
      note.text('');
      try {
        await api('phone_request_resend', { doctype, name }, 'POST');
        note.text(__('Sent again.'));
      } catch (xhr) { note.text(sentence(xhr)); }
    });
    dialog.set_secondary_action(async () => {
      note.text('');
      try {
        await api('phone_request_cancel', { doctype, name }, 'POST');
        clearTimeout(timer);
        poll();
      } catch (xhr) { note.text(sentence(xhr)); }
    });
    dialog.show();
    stateLine.text(STATES.waiting());
    timer = setTimeout(poll, POLL_MS);
  }

  // Every refused call reaches here; only the code `sent_to_phone` with its document is ours.
  $(document).ajaxError((event, xhr) => {
    const answer = xhr && xhr.responseJSON;
    const about = answer && answer.code === 'sent_to_phone' && answer.phone_request;
    if (!about || !about.doctype || !about.name) return;
    if (typeof frappe.hide_msgprint === 'function') frappe.hide_msgprint(true); // the panel says it, once
    show(about.doctype, about.name);
  });
})();
