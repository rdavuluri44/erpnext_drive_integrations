// P416: the people without attendance, day by day. The same three calls as the phone app (custom_hr/API.md).
frappe.pages['attendance-closing'].on_page_load = function (wrapper) {
  const page = frappe.ui.make_app_page({ parent: wrapper, title: __('Missing attendance'), single_column: true });
  const API = 'erpnext_drive_integrations.custom_hr.api.';
  const PAGE = 50;
  const SHOW = { '': __('Open'), missing: __('Missing'), waiting: __('Waiting'), late: __('Late marks'), settled: __('Settled') };
  const WAITS = {
    verification: __('Waits for the engineer'), approval: __('Waits for approval'), hr_confirmation: __('Waits for HR'),
    face_check: __('Waits for the face check'), leave: __('Leave asked for'),
  };
  const WHY = {
    own_record: __('Another HR person enters this'), nobody_else: __('Nobody else in HR can enter this'),
    payroll_done: __('Payroll is done'), not_active: __('Did not work here'),
    computer_only: __('Enter this on a computer'), too_old_to_enter: __('Too long ago'),
  };
  const text = (value) => frappe.utils.escape_html(value === null || value === undefined ? '' : String(value));
  const when = (value) => (value ? text(frappe.datetime.str_to_user(String(value).slice(0, 19))) : '');
  let start = 0;
  let leave_types = [];

  const state = page.add_field({
    fieldname: 'state', label: __('Show'), fieldtype: 'Select', default: '',
    options: Object.keys(SHOW).map((value) => ({ value, label: SHOW[value] })), change: () => load(0),
  });
  const day = page.add_field({ fieldname: 'day', label: __('Day'), fieldtype: 'Date', change: () => load(0) });
  const body = $('<div class="attendance-closing" style="padding: 12px 0"></div>').appendTo(page.main);
  page.set_secondary_action(__('Refresh'), () => load(start));

  function now(row) {
    if (row.state === 'waiting') return text(WAITS[row.waits_for] || __('Waits for approval'));
    if (row.state === 'missing') return text(__('Missing'));
    const by = row.settled_by_name ? ` · ${text(row.settled_by_name)}` : '';
    return text(row.status ? __(row.status) : __('Day off')) + by;
  }

  function late(row) {
    const mark = row.late_mark;
    if (!mark) return '';
    const by = mark.captured_by_name ? `, ${text(mark.captured_by_name)}` : '';
    return `<div class="text-warning">${text(__('Late mark'))}: ${text(__(mark.status || ''))} ${when(mark.captured_at)}${by}</div>`;
  }

  function line(row, hr) {
    const tr = $(`<tr><td>${text(row.employee_name)}<div class="text-muted small">${text(row.employee)}</div></td>
      <td>${text(row.supervisor_name)}</td>
      <td>${now(row)}${late(row)}${row.reason ? `<div class="text-muted small">${text(row.reason)}</div>` : ''}</td>
      <td class="text-right"></td></tr>`);
    const end = tr.find('td').last();
    if (row.may_enter) {
      $('<button class="btn btn-default btn-sm"></button>').text(row.state === 'settled' ? __('Change') : __('Enter'))
        .on('click', () => enter(row)).appendTo(end);
    } else if (WHY[row.why_not]) {
      $('<span class="text-muted small"></span>').text(WHY[row.why_not]).appendTo(end);
    }
    if (hr && row.late_mark && !row.late_mark.seen) {
      $('<button class="btn btn-default btn-sm" style="margin-left: 6px"></button>').text(__('Seen'))
        .on('click', () => send('attendance_closing_late_seen', { name: row.name, revision: row.revision })).appendTo(end);
    }
    return tr;
  }

  function draw(answer) {
    body.empty();
    leave_types = answer.leave_types || [];
    if (!answer.rows.length) {
      $('<p class="text-muted"></p>').text(__('Nobody is missing.')).appendTo(body);
    }
    let shown = null;
    let table = null;
    answer.rows.forEach((row) => {
      const key = `${row.day}|${row.site || ''}`;
      if (key !== shown) {
        shown = key;
        const sum = answer.days.find((d) => d.day === row.day && (d.site || '') === (row.site || '')) || {};
        $('<h5 style="margin-top: 18px"></h5>')
          .text(`${frappe.datetime.str_to_user(row.day)} · ${row.site_label || __('No site')} · ${__('Missing')}: ${sum.missing || 0} · ${__('Waiting')}: ${sum.waiting || 0}`)
          .appendTo(body);
        table = $(`<table class="table"><thead><tr><th>${text(__('Name'))}</th><th>${text(__('Supervisor'))}</th><th>${text(__('Now'))}</th><th></th></tr></thead><tbody></tbody></table>`).appendTo(body).find('tbody');
      }
      line(row, answer.hr).appendTo(table);
    });
    if (answer.left_out) {
      $('<p class="text-muted"></p>').text(__('{0} older days are not shown: payroll is done. Choose Missing to see them.', [answer.left_out])).appendTo(body);
    }
    const paging = $('<div></div>').appendTo(body);
    if (start > 0) $('<button class="btn btn-default btn-sm"></button>').text(__('Previous')).on('click', () => load(Math.max(0, start - PAGE))).appendTo(paging);
    if (answer.more) $('<button class="btn btn-default btn-sm" style="margin-left: 6px"></button>').text(__('Next')).on('click', () => load(start + PAGE)).appendTo(paging);
  }

  function load(from) {
    start = from;
    return frappe.call({
      method: `${API}attendance_closing`, type: 'GET',
      args: { state: state.get_value() || '', day: day.get_value() || '', start, limit: PAGE },
      callback: (r) => { if (r.message) draw(r.message); },
      error: () => { body.empty(); $('<p class="text-muted"></p>').text(__('The list could not be loaded.')).appendTo(body); },
    });
  }

  function send(method, args, done) {
    return frappe.call({
      method: API + method, type: 'POST', freeze: true, args: Object.assign({ request_id: frappe.utils.get_random(24) }, args),
      callback: (r) => { if (r.message) { if (done) done(); load(start); } },
    });
  }

  function enter(row) {
    const dialog = new frappe.ui.Dialog({
      title: `${text(row.employee_name)}, ${text(frappe.datetime.str_to_user(row.day))}`,
      fields: [
        { fieldname: 'status', label: __('Attendance'), fieldtype: 'Select', reqd: 1, options: ['', 'Present', 'Half Day', 'Absent', 'On Leave'] },
        {
          fieldname: 'leave_type', label: __('Kind of leave'), fieldtype: 'Select', options: [''].concat(leave_types),
          depends_on: "eval:doc.status==='On Leave'", mandatory_depends_on: "eval:doc.status==='On Leave'",
          description: __('The leave approver decides it.'),
        },
        { fieldname: 'reason', label: __('Reason'), fieldtype: 'Small Text', reqd: 1 },
      ],
      primary_action_label: __('Save'),
      primary_action: (values) => {
        send('attendance_closing_enter', {
          name: row.name, revision: row.revision, status: values.status, reason: values.reason,
          leave_type: values.status === 'On Leave' ? values.leave_type : '',
        }, () => dialog.hide());
      },
    });
    dialog.show();
  }

  wrapper.attendance_closing_load = () => load(0);
};

frappe.pages['attendance-closing'].on_page_show = function (wrapper) {
  if (wrapper.attendance_closing_load) wrapper.attendance_closing_load();
};
