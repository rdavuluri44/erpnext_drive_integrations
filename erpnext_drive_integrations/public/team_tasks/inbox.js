/* The Inbox on the Desk's home page (P121, step 2; owner, 29 November 2026: one Inbox is the home).
 *
 * It fills the Desk's home view (#ph-homeview) with what the call
 * erpnext_drive_integrations.team_tasks.inbox.home returns for the signed-in person: three cards, then
 * "Needs my decision", "My work" (Mine | Team for supervisors and above), "For my information" and the dashboards.
 * The headings are drawn at once, before the answer comes, so the page never looks empty. Parts that have no
 * source yet arrive as examples and are marked "Example".
 *
 * Every text is set as text, never as markup. A click opens the thing in the business system inside the Desk: the
 * Desk is asked through the event "ph:open"; a Desk that does not answer it is reloaded with ?open=<path>.
 * Colours come from the Desk's own variables, so light and dark follow the Desk.
 */
(() => {
  'use strict';
  const CALL = '/api/method/erpnext_drive_integrations.team_tasks.inbox.home';
  const REFRESH_MS = 120000;
  const HEADINGS = {decide: 'Needs my decision', work: 'My work', inform: 'For my information',
                    dashboards: 'Dashboards'};
  const READ = '/api/method/erpnext_drive_integrations.team_tasks.inbox.read';
  const GROUPS = [['overdue', 'Overdue'], ['today', 'Today'], ['this_week', 'This week'], ['later', 'Later']];
  const KIND = {approval: 'Approval', verify: 'To check', returned: 'Returned to me',
                confirm: 'Done, waiting for my confirmation', unassigned: 'No person yet'};
  let box = null, view = 'mine', last = null, loading = false, wasHome = true, token = null, typing = false;

  const el = (tag, cls, text) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  };
  // Dates as dd-MMM-yy (22-Dec-26), the site's date format on our own pages (owner, 22 December 2026).
  const MONTHS = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  const when = (stamp) => {
    if (!stamp) return '';
    const d = new Date(String(stamp).replace(' ', 'T'));
    return isNaN(d) ? String(stamp) : String(d.getDate()).padStart(2, '0') + '-' + MONTHS[d.getMonth()] + '-' + String(d.getFullYear() % 100).padStart(2, '0');
  };

  function open(path, url) {
    if (url && /^https:\/\//.test(url)) { window.open(url, '_blank', 'noopener'); return; }
    if (!path || !/^\/desk\/[^\s\\]*$/.test(path)) return;
    const asked = new CustomEvent('ph:open', {detail: {app: 'erp', path}, cancelable: true});
    if (!document.dispatchEvent(asked)) return;  // the Desk opened it
    location.assign(location.pathname + '?open=' + encodeURIComponent(path));
  }

  function badge(text) { return el('span', 'ph-ib-example', text || 'Example'); }

  function section(id, title, extra) {
    const s = el('section', 'ph-ib-section');
    s.dataset.part = id;
    const head = el('div', 'ph-ib-head');
    head.append(el('h2', '', title));
    if (extra) head.append(extra);
    s.append(head);
    const body = el('div', 'ph-ib-body');
    body.append(el('p', 'ph-ib-quiet', 'Loading…'));
    s.append(body);
    return s;
  }

  function line(title, detail, onClick, mark) {
    const b = el(onClick ? 'button' : 'div', 'ph-ib-line');
    if (onClick) { b.type = 'button'; b.addEventListener('click', onClick); }
    const t = el('span', 'ph-ib-title', title);
    b.append(t);
    if (mark) b.append(mark);
    if (detail) b.append(el('small', '', detail));
    return b;
  }

  function skeleton() {
    box.replaceChildren();
    // Owner, 30 November 2026: two columns. Left: the dashboard cards, one below another. Right: approvals, mail,
    // chat, then decisions, tasks and notices. On a narrow screen the right column comes first.
    const inner = el('div', 'ph-ib');
    const left = el('div', 'ph-ib-left');
    const right = el('div', 'ph-ib-right');
    inner.append(left, right);
    const cards = el('div', 'ph-ib-cards');
    for (const [id, name] of [['approvals', 'Approvals'], ['mail', 'Mail'], ['chat', 'Chat']]) {
      const c = el('div', 'ph-ib-card');
      c.dataset.card = id;
      c.append(el('h3', '', name), el('p', 'ph-ib-quiet', '…'));
      cards.append(c);
    }
    right.append(cards);
    const switcher = el('div', 'ph-ib-switch');
    switcher.hidden = true;
    for (const [id, name] of [['mine', 'Mine'], ['team', 'Team']]) {
      const b = el('button', '', name);
      b.type = 'button';
      b.dataset.view = id;
      b.setAttribute('aria-pressed', String(id === view));
      b.addEventListener('click', () => { view = id; if (last) draw(last); });
      switcher.append(b);
    }
    const allRead = el('button', 'ph-ib-allread', 'Mark all as read');
    allRead.type = 'button';
    allRead.hidden = true;
    allRead.addEventListener('click', () => {
      if (!last) return;
      const keys = last.inform.filter((n) => n.kind !== 'alert').map((n) => n.key);
      last.inform = last.inform.filter((n) => n.kind === 'alert');
      markRead(keys);
      drawInform(last);
    });
    for (const id of ['decide', 'work', 'inform'])
      right.append(section(id, HEADINGS[id], id === 'work' ? switcher : (id === 'inform' ? allRead : null)));
    left.append(section('dashboards', HEADINGS.dashboards, null));
    box.append(inner);
  }

  const part = (id) => box.querySelector('[data-part="' + id + '"] .ph-ib-body');

  function drawCards(data) {
    const a = data.cards.approvals, m = data.cards.mail, c = data.cards.chat;
    const fill = (id, figure, label, lines, example) => {
      const card = box.querySelector('[data-card="' + id + '"]');
      card.replaceChildren(el('h3', '', (data.card_titles || {})[id] || id));
      if (example) card.querySelector('h3').append(badge());
      card.append(el('p', 'ph-ib-figure', figure), el('small', 'ph-ib-quiet', label));
      for (const text of lines || []) card.append(el('p', 'ph-ib-cardline', text));
    };
    fill('approvals', a.count, 'waiting for me',
         a.alerts ? [a.alerts + (a.alerts === 1 ? ' open alert' : ' open alerts')] : [], false);
    fill('mail', m.unread, 'unread', m.lines, m.example);
    fill('chat', c.mentions, 'mentions', c.lines, c.example);
  }

  // The small line under a decision and under a task; also what the two clients keep (keepCopy).
  const decideDetail = (item) => [KIND[item.kind] || item.kind, item.state, item.site,
    item.deadline ? 'by ' + when(item.deadline) : (item.since ? 'since ' + when(item.since) : '')].filter(Boolean).join(' · ');
  const taskDetail = (t) => [t.project, t.department, t.due_date ? 'due ' + when(t.due_date) : '',
    t.days_late ? t.days_late + (t.days_late === 1 ? ' day late' : ' days late') : '', t.state].filter(Boolean).join(' · ');

  // P198: the Windows client (window.desktopClient) keeps the last-read Inbox and tasks in its memory, for reading without
  // a connection. The server names the lines that may be kept (team_tasks/offline_copy.py: no pay, no amounts); without
  // that answer nothing is kept. Each line is {title, detail}, the words shown here.
  // A thin client does the same when its list "can" names offline-1229; it gets the lines as a message of this window. Its word may
  // come after the first reading (the event "thinclient-info"): then the Inbox is read once more, with the question for the lines.
  const program = () => { try { return typeof window.desktopClient.keepOffline === 'function'; } catch (_) { return false; } };
  const thin = () => { try { return !window.desktopClient && Array.isArray(window.thinclientInfo.can) && window.thinclientInfo.can.includes('offline-1229'); } catch (_) { return false; } };
  const keeps = () => program() || thin();
  let left = false;  // the person signs out: an answer that comes now is not kept any more
  function hand(inbox, tasks) {
    if (program()) window.desktopClient.keepOffline(inbox, tasks);
    else if (thin()) window.postMessage({source: 'desk', type: 'keep-offline', inbox, tasks}, location.origin);
  }
  function keepCopy(data) {
    if (left || !keeps()) return;
    const ok = data.offline || {}, may = {inbox: new Set(ok.inbox || []), tasks: new Set(ok.tasks || [])};
    const text = (title, detail) => ({title: String(title || '').slice(0, 200), detail: String(detail || '').slice(0, 200)});
    const tasks = GROUPS.flatMap(([id]) => ((data.work || {}).groups || {})[id] || []);
    try {
      hand(
        data.decide.filter((i) => may.inbox.has(i.key)).map((i) => text(i.title || i.name, decideDetail(i))),
        tasks.filter((t) => may.tasks.has(t.name)).map((t) => text(t.title, taskDetail(t))));
    } catch (_) { /* the Desk goes on without it */ }
  }

  function drawDecide(data) {
    const body = part('decide');
    body.replaceChildren();
    if (!data.decide.length) { body.append(el('p', 'ph-ib-quiet', 'Nothing waits for your decision.')); return; }
    for (const item of data.decide) {
      const detail = decideDetail(item);
      const mark = item.days_late ? el('span', 'ph-ib-late', 'late') : null;
      body.append(line(item.title || item.name, detail, item.path ? () => open(item.path) : null, mark));
    }
  }

  function taskLine(t) {
    return line(t.title, taskDetail(t), () => open('/desk/team-task/' + encodeURIComponent(t.name)),
                t.days_late ? el('span', 'ph-ib-late', 'late') : null);
  }

  function drawWork(data) {
    const body = part('work');
    body.replaceChildren();
    const switcher = box.querySelector('.ph-ib-switch');
    switcher.hidden = !data.can_team;
    for (const b of switcher.querySelectorAll('button')) b.setAttribute('aria-pressed', String(b.dataset.view === view));
    if (view === 'team' && data.team) { drawTeam(body, data.team); return; }
    let any = false;
    for (const [id, name] of GROUPS) {
      const found = (data.work.groups || {})[id] || [];
      if (!found.length) continue;
      any = true;
      body.append(el('h3', 'ph-ib-group', name + ' (' + found.length + ')'));
      for (const t of found) body.append(taskLine(t));
    }
    const given = data.work.given_by_me || [];
    if (given.length) {
      any = true;
      body.append(el('h3', 'ph-ib-group', 'Given by me (' + given.length + ')'));
      for (const t of given) body.append(taskLine(t));
    }
    if (!any) body.append(el('p', 'ph-ib-quiet', 'No open work for you.'));
  }

  function drawTeam(body, team) {
    const n = team.numbers || {};
    const nums = el('div', 'ph-ib-numbers');
    for (const [key, name] of [['open', 'Open'], ['due_soon', 'Due this week'], ['overdue', 'Overdue'],
                               ['needs_me', 'Needs me']]) {
      const cell = el('div', 'ph-ib-number');
      cell.append(el('strong', '', n[key] || 0), el('small', '', name));
      nums.append(cell);
    }
    body.append(nums);
    const speed = team.turnaround && team.turnaround.total;
    if (speed && speed.done)
      body.append(el('p', 'ph-ib-quiet', 'Last ' + team.turnaround.days + ' days: ' + speed.done + ' done, ' +
                     speed.share_on_time + '% on time, ' + speed.average_days + ' days on average.'));
    if ((team.by_person || []).length) {
      body.append(el('h3', 'ph-ib-group', 'By person'));
      for (const p of team.by_person)
        body.append(line(p.label, p.open + ' open · ' + p.due_soon + ' due soon · ' + p.overdue + ' overdue', null,
                         p.overdue ? el('span', 'ph-ib-late', p.overdue + ' late') : null));
    }
    if ((team.tasks || []).length) {
      body.append(el('h3', 'ph-ib-group', 'Tasks'));
      for (const t of team.tasks) body.append(taskLine(t));
    } else body.append(el('p', 'ph-ib-quiet', 'No open work in your team.'));
  }

  async function markRead(keys) {
    if (!keys.length || !token) return;
    try {
      await fetch(READ, {method: 'POST', credentials: 'same-origin',
                         headers: {Accept: 'application/json', 'Content-Type': 'application/json',
                                   'X-Frappe-CSRF-Token': token},
                         body: JSON.stringify({keys})});
    } catch (_) { /* it stays unread and shows again next time */ }
  }

  // A fault with a number of its own (admin_alerts/problems.py): "Take it", and for who has it "Solved" with one line on the cause.
  const PROBLEMS = '/api/method/erpnext_drive_integrations.admin_alerts.problems.';
  async function onProblem(call, body) {
    try {
      await fetch(PROBLEMS + call, {method: 'POST', credentials: 'same-origin',
                                    headers: {Accept: 'application/json', 'Content-Type': 'application/json', 'X-Frappe-CSRF-Token': token},
                                    body: JSON.stringify(body)});
    } catch (_) { /* the list below says how it is */ }
    typing = false;
    load();
  }
  function problemLine(n, b) {
    const box_ = el('div', 'ph-ib-problem'), button = (name, run) => {
      const x = el('button', 'ph-ib-do', name);
      x.type = 'button';
      x.addEventListener('click', run);
      return x;
    };
    box_.append(b);
    const number = n.problem.number;
    if (n.problem.state === 'open') box_.append(button('Take it', () => onProblem('take', {problem: number})));
    if (n.problem.state === 'mine') {
      const cause = el('input', 'ph-ib-cause');
      cause.maxLength = 140;
      cause.setAttribute('aria-label', 'Solved');
      cause.addEventListener('input', () => { typing = !!cause.value; });
      box_.append(cause, button('Solved', () => { if (cause.value.trim()) onProblem('solve', {problem: number, cause: cause.value}); else cause.focus(); }));
    }
    return box_;
  }

  function drawInform(data) {
    const body = part('inform');
    body.replaceChildren();
    const all = box.querySelector('.ph-ib-allread');
    const notices = data.inform.filter((n) => n.kind !== 'alert');
    if (all) all.hidden = !notices.length;
    if (!data.inform.length) { body.append(el('p', 'ph-ib-quiet', 'Nothing new for you.')); return; }
    for (const n of data.inform) {
      const detail = [n.kind === 'alert' ? 'Alert' : '', n.reason, n.state, n.site, when(n.at)]
        .filter(Boolean).join(' · ');
      const mark = n.kind === 'alert' ? el('span', 'ph-ib-sev ph-ib-' + (n.severity || 'info'), n.severity || 'info')
                                      : el('span', 'ph-ib-dot', 'new');
      const act = n.kind === 'alert'
        ? ((n.path || n.url) ? () => open(n.path, n.url) : null)
        : () => { markRead([n.key]); b.remove(); if (n.path) open(n.path); };
      const b = line(n.subject || n.title || n.name, detail, act, mark);
      body.append(n.problem ? problemLine(n, b) : b);
    }
  }

  function drawDashboards(data) {
    const body = part('dashboards');
    body.replaceChildren();
    const grid = el('div', 'ph-ib-tiles');
    for (const d of data.dashboards) {
      const tile = el('div', 'ph-ib-tile');
      const head = el('h3', '', d.name);
      if (d.example) head.append(badge());
      tile.append(head, el('p', 'ph-ib-figure', d.figure), el('small', 'ph-ib-quiet', d.note || ''));
      grid.append(tile);
    }
    body.append(grid);
  }

  function draw(data) {
    last = data;
    token = data.csrf_token || token;
    drawCards(data);
    drawDecide(data);
    drawWork(data);
    if (!typing) drawInform(data);  // a cause being typed is not wiped by the refresh
    drawDashboards(data);
  }

  function failed() {
    for (const id of ['decide', 'work', 'inform', 'dashboards']) {
      const body = part(id);
      if (body && body.querySelector('.ph-ib-quiet') && !last)
        body.replaceChildren(el('p', 'ph-ib-quiet', 'Could not load. It will try again.'));
    }
  }

  let again = false;
  async function load() {
    if (loading || !box) return;
    loading = true;
    const lines = keeps();
    try {
      const r = await fetch(CALL + (lines ? '?offline=1' : ''), {credentials: 'same-origin', headers: {Accept: 'application/json'}});
      if (!r.ok) throw new Error(String(r.status));
      const data = (await r.json()).message;
      if (data && data.ok) { draw(data); if (lines) keepCopy(data); } else failed();
    } catch (_) { failed(); } finally { loading = false; if (again) { again = false; load(); } }
  }

  // The thin client's word, once: a Desk that has just opened begins with no copy, whoever had it before.
  let word = false;
  function thinWord() {
    if (word || left || !box || !thin()) return;
    word = true;
    hand([], []);
    if (loading) again = true; else load();
  }

  const onHome = () => !document.body.classList.contains('ph-active');

  function start() {
    box = document.getElementById('ph-homeview');
    if (!box) return;  // a Desk page without a home view: nothing to fill
    box.classList.add('ph-inbox-on');
    box.setAttribute('aria-label', 'Inbox');
    skeleton();
    addEventListener('thinclient-info', thinWord);
    document.addEventListener('ph:signs-out', () => { left = true; if (thin()) hand([], []); });
    thinWord();
    load();
    // Fresh figures when the person comes back to the home page, and every two minutes while it is shown.
    new MutationObserver(() => { const home = onHome(); if (home && !wasHome) load(); wasHome = home; })
      .observe(document.body, {attributes: true, attributeFilter: ['class']});
    setInterval(async () => {
      if (!onHome() || document.hidden) return;
      await load();
      document.dispatchEvent(new CustomEvent('ph:inbox-read'));   // the Desk reads its number again
    }, REFRESH_MS);
  }

  const css = document.createElement('link');
  css.rel = 'stylesheet';
  css.href = '/assets/erpnext_drive_integrations/team_tasks/inbox.css';
  document.head.append(css);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
