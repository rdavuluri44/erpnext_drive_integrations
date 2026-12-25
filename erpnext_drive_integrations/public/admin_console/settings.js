// The settings of the admin console: find one, read what it does and what a change would touch, and go to the page where
// the change is started. Nothing here changes anything: a change starts on /admin-computer and is confirmed on the
// admin's own key phone. What the server sends is written as text only.
(function () {
  'use strict';
  const AC = window.AdminConsole, el = AC.el;
  const CALLS = 'erpnext_drive_integrations.admin_board.console_settings.';
  const TYPING_MS = 400;
  const SAY = {
    reading: 'Reading the settings.',
    look: 'Reading what a change would touch.',
    uncounted: 'How many people this touches is not counted here.',
    whenUnknown: 'This page does not know when a new value starts to count.',
    pick: 'Pick an item on the left to check its details and decide.',
    nothing: 'No setting found.',
    unknown: 'This setting was not found. Pick one from the list.',
    ownerOnly: 'Only the owner can change this security setting.',
    ownerRead: 'You can read it and its history here.',
    wrong: 'This value cannot be used.',
    same: 'This is the value now. Change it first.',
    change: 'Change it with your key phone',
    changeNote: 'Nothing is saved on this computer. The next page shows a code for your key phone.',
  };
  // The settings pages by the names the phone app gives them, for a setting the server names no topic for.
  const PAGES = {app: 'Phone app', face: 'Face check', signup: 'Phone sign-up', approvals: 'Who approves what',
    exceptions: 'Attendance problems', crash: 'Crash reports', notifications: 'Reminders and notices'};
  const SCOPE = {company: ['company', 'All sites'], site: ['sites', 'One site only'], role: ['role', 'By role']};

  // ---------- shared with people.js and history.js ----------
  /** Read one part into its own box. An answer that comes after a newer question, or after the box was left, is dropped. */
  async function read(box, words, get, show) {
    const now = box.turn = (box.turn || 0) + 1;
    const mine = () => now === box.turn && box.isConnected;
    AC.state(box, 'reading', {words});
    try {
      const found = await get();
      if (!mine()) return;
      box.replaceChildren();
      show(found);
    } catch (error) {
      if (mine()) AC.problem(box, error, () => read(box, words, get, show));
    }
  }
  /** The page that starts a change, filled in. It shows the code for the key phone; it saves nothing either. */
  // Asked by the Desk before signing out: is something here not saved yet? (session.js asks it)
  let draft = null;
  window.cloudUnsaved = () => Boolean(draft && draft());
  const changeUrl = (page, key, value) => '/admin-computer#' + [page, key, value].map(encodeURIComponent).join('/')
    + (AC.look && AC.look() ? '/' + AC.look() : '');
  const pill = (icon, words, tone) => el('span', {className: 'ac-pill ' + (tone || '')}, AC.icon(icon), el('span', {textContent: words}));
  const search = (field) => el('div', {className: 'ac-search'}, AC.icon('search'), field, el('kbd', {textContent: '/', 'aria-hidden': 'true'}));
  window.AdminViews = {read, changeUrl, pill, search};

  // ---------- values ----------
  const asText = (value) => (value === null || value === undefined ? '' : Array.isArray(value) ? value.join('\n')
    : value === true ? '1' : value === false ? '0' : String(value).trim());
  const lines = (text) => text.split('\n').map((line) => line.trim()).filter(Boolean);
  /** The value as text, a number always written the same way (5.0 is 5). */
  function plain(item, value) {
    const text = asText(value);
    return item.kind === 'number' && text !== '' && Number.isFinite(Number(text)) ? String(Number(text)) : text;
  }
  /** What applies: the stored value, or the default when nothing is stored. */
  const inForce = (item) => plain(item, item.value) || plain(item, item.default);
  function shown(item, text) {
    if (item.kind === 'number' && text !== '' && Number.isFinite(Number(text))) return AC.number(Number(text)); // 25,000
    if (item.kind === 'yes_no') return ['1', 'yes'].includes(text) ? 'Yes' : ['0', 'no'].includes(text) ? 'No' : text;
    return lines(text).join(', ');
  }
  /** As the phone says a value: "Default (7)" when nothing is stored. */
  function words(item, value) {
    const text = plain(item, value), normal = plain(item, item.default);
    return text ? shown(item, text) : normal ? 'Default (' + shown(item, normal) + ')' : 'Not set';
  }

  // ---------- the list ----------
  const FILTERS = [['changed', 'Changed', 'check', (item) => item.changed],
    ['owner', 'Owner only', 'lock', (item) => item.owner_only],
    ['site', 'One site only', 'sites', (item) => item.scope === 'site']];
  const urlOf = (item) => '#/settings/' + encodeURIComponent(item.page) + '/' + encodeURIComponent(item.key);

  /** The plain topics in the server's order; a setting without one stands under its settings page. Never by its label. */
  function groups(data, items) {
    const all = new Map((data.topics || []).map((topic) => [topic.id, {title: topic.title, items: []}]));
    for (const item of items) {
      const id = all.has(item.topic) ? item.topic : 'page:' + item.page;
      if (!all.has(id)) all.set(id, {title: PAGES[item.page] || item.page, items: []});
      all.get(id).items.push(item);
    }
    return [...all.values()].filter((group) => group.items.length);
  }
  const pills = (item) => el('span', {className: 'av-pills'}, scopes && SCOPE[item.scope] ? pill(...SCOPE[item.scope]) : null,
    item.owner_only ? pill('lock', 'Owner only') : null, item.changed ? pill('check', 'Changed') : null);

  const row = (item) => el('li', {}, el('a', {className: 'ac-row', href: urlOf(item)},
    el('span', {className: 'ac-row-text'}, el('strong', {textContent: item.label}),
      item.why ? el('span', {className: 'ac-soft av-why', textContent: item.why}) : null, pills(item)),
    el('span', {className: 'av-value', textContent: words(item, item.value)}), AC.icon('chevron')));

  /** The version of the settings, and how many phones have it when the server knows. */
  function version(data) {
    const all = data.rollout && typeof data.rollout.total === 'number' ? data.rollout : null;
    const has = data.version !== null && data.version !== undefined;
    if (!has && !all) return null;
    const late = all ? all.total - all.with_it : 0;
    return el('div', {className: 'ac-card'},
      el('p', {}, el('strong', {textContent: [has ? 'Settings version ' + data.version : '',
        all ? AC.number(all.with_it) + ' of ' + AC.number(all.total) + ' phones have it' : ''].filter(Boolean).join(' · ')})),
      late > 0 ? el('p', {className: 'ac-soft', textContent: AC.number(late) + ' phones not yet'}) : null);
  }
  /** Settings that need a look, in the server's own words. */
  const problems = (data) => ((data.problems || []).length ? el('div', {className: 'ac-card'},
    AC.line('warning', 'Settings that need a look', 'ac-warn'),
    el('ul', {className: 'av-notes'}, data.problems.map((each) => el('li', {textContent: typeof each === 'string' ? each
      : (each.key || !PAGES[each.page] ? '' : PAGES[each.page] + ': ') + each.message})))) : null);

  function list(pane) {
    const rows = el('div', {}), only = new Set();
    const field = el('input', {type: 'search', maxLength: 100, autocomplete: 'off',
      placeholder: 'Search: lock, photo, check-in', 'aria-label': 'Search the settings', oninput: show});
    const chips = FILTERS.filter(([id]) => id !== 'site' || data.items.some((item) => item.scope === 'site')).map(([id, title, icon, test]) => {
      const chip = el('button', {type: 'button', className: 'av-chip', 'aria-pressed': 'false', onclick: () => {
        if (!only.delete(id)) only.add(id);
        chip.setAttribute('aria-pressed', String(only.has(id)));
        show();
      }}, AC.icon(icon), el('span', {textContent: title + ' (' + AC.number(data.items.filter(test).length) + ')'}));
      return chip;
    });
    function matches(item) {
      const text = [item.label, item.why, item.example, item.key].map(asText).join(' ').toLowerCase();
      return field.value.trim().toLowerCase().split(/\s+/).every((word) => text.includes(word))
        && FILTERS.every(([id, , , test]) => !only.has(id) || test(item));
    }
    function show() {
      const found = groups(data, data.items.filter(matches));
      if (!found.length) AC.state(rows, 'empty', {words: SAY.nothing, icon: 'search'});
      else {
        rows.replaceChildren(...found.map((group) => el('section', {}, el('h2', {className: 'av-topic', textContent: group.title}),
          el('ul', {className: 'ac-card av-list'}, group.items.map(row)))));
      }
      mark();
    }
    pane.replaceChildren(...[version(data), problems(data), search(field), el('div', {className: 'av-chips'}, chips), rows].filter(Boolean));
    show();
  }

  // ---------- one setting ----------
  /** The control for the setting's kind. `changed(text)` hears every new value. */
  function editor(item, changed) {
    const start = inForce(item), many = (item.choices || []).length > 0, named = {'aria-label': item.label};
    const choice = (props, words) => el('label', {className: 'av-choice'}, el('input', props), el('span', {textContent: words}));
    if (item.kind === 'yes_no' || (item.kind === 'choice' && many)) {
      const values = many ? item.choices.map(asText) : ['yes', 'no'].includes(start) ? ['yes', 'no'] : ['1', '0'];
      return el('fieldset', Object.assign({className: 'av-choices'}, named), values.map((value) => choice(
        {type: 'radio', name: 'av-value', value, checked: value === start, onchange: () => changed(value)}, shown(item, value))));
    }
    if (item.kind === 'choices' && many) {
      let picked = lines(start); // the order that is stored stays; one that is added goes to the end
      return el('fieldset', Object.assign({className: 'av-choices'}, named), item.choices.map(asText).map((value) => choice(
        {type: 'checkbox', value, checked: picked.includes(value), onchange: (event) => {
          picked = picked.filter((each) => each !== value).concat(event.target.checked ? [value] : []);
          changed(picked.join('\n'));
        }}, value)));
    }
    if (item.kind === 'number') {
      const decimals = Math.max(...[start, plain(item, item.default)].map((text) => (text.split('.')[1] || '').length));
      const field = el('input', Object.assign({type: 'text', inputMode: 'decimal', maxLength: 20, autocomplete: 'off', value: start,
        oninput: () => changed(plain(item, field.value))}, named));
      const step = (sign, title) => el('button', {type: 'button', className: 'ac-button av-step', 'aria-label': title,
        textContent: sign > 0 ? '+' : '-', onclick: () => {
          const from = Number(field.value);
          field.value = ((Number.isFinite(from) ? from : 0) + sign / 10 ** decimals).toFixed(decimals);
          changed(plain(item, field.value));
        }});
      return el('div', {className: 'av-stepper'}, step(-1, 'Less'), field, step(1, 'More'));
    }
    const rows = Array.isArray(item.default) || Array.isArray(item.value) || ['choices', 'roles', 'users', 'domains', 'rooms'].includes(item.kind);
    const field = el(rows ? 'textarea' : 'input', Object.assign({maxLength: 4000, autocomplete: 'off', value: start,
      oninput: () => changed(asText(field.value))}, named));
    return rows ? el('label', {}, 'One per line', field) : field;
  }

  // When a change counts: from the server's own field, never from the label.
  const WHEN = {
    now: () => 'Works from now.',
    next_checkin: (item) => 'Counts for new check-ins. Check-ins already open keep ' + shown(item, inForce(item))
      + (item.key.endsWith('_hours') ? ' hours' : '') + '.',
    next_sync: () => 'Each phone gets it when it next has signal.',
    server_now_phone_later: () => 'The server uses it from now. Each phone shows it when it next has signal.',
    new_ones: () => 'Counts for new ones. Those already waiting keep the old time.',
    stricter_of_both: () => 'For a check-in made before the change, the stricter of the old and the new value counts.',
    waits_finish: () => 'Works from now. A wait that is already running keeps the old time.',
    retry_waits: () => 'Works from now. A capture whose last try failed keeps its old waiting time.',
    new_captures: () => 'Counts for face captures that arrive from now. Those already waiting keep the old value.',
    receiver_later: () => 'The server uses it from now. The receiver phone gets it when it next checks in.',
    next_mailbox_list: () => 'Counts when the server next reads the list of mailboxes, after at most an hour.',
    no_effect: () => 'A new value changes nothing today.',
  };
  /** Where, who, when and the warning. A missing number of people and a missing time are said, so nothing reads as "touches nobody". */
  function facts(item, found) {
    const say = (part) => (typeof part.count !== 'number' ? part.words || '' : part.words ? part.words + ' (' + AC.number(part.count) + ')' : AC.number(part.count));
    const line = (icon, title, text) => (text ? AC.line(icon, title + ': ' + text) : null);
    const who = found.who || {}, when = WHEN[found.applies || item.applies];
    return [line('sites', 'Where', say(found.where || {})), line('people', 'Who', say(who)),
      line('role', 'Not for roles with their own list', lines(asText(who.except_roles)).join(', ')),
      typeof who.count === 'number' ? null : AC.line('people', SAY.uncounted),
      AC.line('clock', when ? when(item) : SAY.whenUnknown),
      found.warning ? AC.line('warning', found.warning, 'ac-warn') : null].filter(Boolean);
  }
  const box = (title, content, name) => el('div', {className: 'av-box ' + (name || '')}, el('p', {className: 'ac-soft', textContent: title}), content);
  const big = (text) => el('p', {className: 'ac-value', textContent: text});

  function detail(pane, item) {
    const now = inForce(item), normal = plain(item, item.default), show = (text) => shown(item, text || normal) || 'Not set';
    const impact = el('div', {className: 'av-facts'}), message = el('div', {role: 'status'}), past = el('div', {});
    const after = big(show(now));
    let value = now, refused = '', turn = 0, timer = 0;
    draft = () => after.isConnected && value !== now;

    /** Ask what the value typed now would touch. An answer about an earlier value is dropped. */
    async function look() {
      const mine = ++turn, asked = value;
      try {
        const found = await AC.call(CALLS + 'impact', {page: item.page, key: item.key, value: asked});
        if (mine !== turn || !impact.isConnected) return;
        impact.replaceChildren(...facts(item, found));
        if (asked === now) return; // nothing is changed yet, so nothing can be wrong with it
        refused = found.valid === false ? found.message || SAY.wrong : '';
        if (refused) message.replaceChildren(AC.line('warning', refused, 'ac-bad'));
        else if (found.after !== null && found.after !== undefined) after.textContent = show(plain(item, found.after));
      } catch (error) {
        if (mine !== turn || !impact.isConnected) return;
        AC.problem(impact, error, look);
      }
    }
    function typed(text) {
      value = text;
      refused = '';
      turn += 1;
      after.textContent = show(text);
      message.replaceChildren();
      clearTimeout(timer);
      timer = setTimeout(() => { if (impact.isConnected) look(); }, TYPING_MS);
    }
    function go() {
      const wrong = (value || normal) === now ? SAY.same : refused;
      if (wrong) message.replaceChildren(AC.line('warning', wrong, 'ac-bad'));
      else location.href = changeUrl(item.page, item.key, value);
    }
    const limits = [item.range ? 'Allowed: ' + item.range : '', normal ? 'Default: ' + show(normal) : ''].filter(Boolean)
      .map((text) => el('p', {className: 'ac-soft', textContent: text}));
    const title = el('h2', {textContent: item.label, tabIndex: -1});
    pane.replaceChildren(...[
      el('a', {className: 'ac-button ac-back', href: '#/settings'}, AC.icon('back'), 'Back to settings'), title, pills(item),
      item.why || item.example ? el('section', {className: 'ac-card'}, item.why ? el('p', {className: 'av-why av-strong', textContent: item.why}) : null,
        item.example ? el('p', {className: 'av-example', textContent: 'Example: ' + item.example}) : null) : null,
      el('section', {className: 'ac-card'}, el('h3', {textContent: 'What happens if you change this'}), impact),
      item.owner_only
        ? el('section', {className: 'ac-card'}, box('Now', big(words(item, item.value))), limits, AC.line('lock', SAY.ownerOnly),
          el('p', {textContent: SAY.ownerRead}))
        : el('section', {className: 'ac-card'}, editor(item, typed), limits,
          el('div', {className: 'av-two'}, box('Now', big(words(item, item.value))), box('After', after, 'av-after')),
          message, AC.button(SAY.change, go, 'ac-main'), el('p', {className: 'ac-soft', textContent: SAY.changeNote})),
      el('section', {className: 'ac-card'}, el('h3', {textContent: 'History'}), past),
    ].filter(Boolean));
    AC.state(impact, 'reading', {words: SAY.look});
    look();
    window.AdminViews.recent(past, item);
  }

  // ---------- the view ----------
  let scopes = false; // whether the settings differ in what they count for; one and the same for all says nothing
  let data = null, chosen = null, wanted = [], split = null, left = null, right = null, missing = null;

  const rowOf = (item) => [...left.querySelectorAll('a.ac-row')].find((link) => link.getAttribute('href') === urlOf(item));
  function mark() {
    for (const link of left.querySelectorAll('a.ac-row')) {
      if (chosen && link.getAttribute('href') === urlOf(chosen)) link.setAttribute('aria-current', 'true');
      else link.removeAttribute('aria-current');
    }
  }
  /** Brings one topic's part of the long list to the top. */
  function toTopic(title) {
    const at = [...left.querySelectorAll('h2')].find((each) => each.textContent === title);
    if (at && at.scrollIntoView) at.scrollIntoView({block: 'start'});
  }
  /** The topics beside the long list, until a setting is picked. */
  function topics() {
    return el('section', {className: 'ac-card av-topics'}, groups(data, data.items).map((group) => el('button', {type: 'button', className: 'ac-row',
      onclick: () => toTopic(group.title)}, el('span', {className: 'ac-row-text'}, el('strong', {textContent: group.title})),
    el('span', {className: 'av-value', textContent: AC.number(group.items.length)}), AC.icon('chevron'))));
  }
  /** The wanted setting beside the list; the list itself stays as it is. `moved`: from one to the other on this view. */
  function choose(moved) {
    const before = chosen;
    chosen = data.items.find((each) => each.page === wanted[0] && each.key === wanted[1]) || null;
    split.toggleAttribute('data-open', Boolean(chosen));
    mark();
    if (chosen) detail(right, chosen);
    else right.replaceChildren(el('div', {className: 'ac-card ac-state av-pick'}, AC.icon('shield'), el('p', {textContent: SAY.pick})), topics());
    const topic = wanted.length === 1 && (data.topics || []).find((each) => each.id === wanted[0]); // '#/settings/<topic>': a job of the start page
    missing.hidden = Boolean(chosen || topic) || !wanted.length;
    if (topic) toTopic(topic.title);
    if (!moved) return;
    right.scrollTop = 0;
    if (chosen) {
      if (matchMedia('(max-width: 839.98px)').matches) window.scrollTo(0, 0);
      right.querySelector('h2').focus({preventScroll: true});
    } else if (before && rowOf(before)) rowOf(before).focus();
  }
  function open(box, parts) {
    data = chosen = null;
    wanted = parts;
    read(box, SAY.reading, () => AC.call(CALLS + 'settings'), (found) => {
      data = found;
      scopes = new Set(found.items.map((item) => item.scope || '')).size > 1;
      left = el('div', {className: 'ac-list'});
      right = el('div', {className: 'ac-detail'});
      split = el('div', {className: 'ac-split'}, left, right);
      missing = AC.line('warning', SAY.unknown, 'ac-warn');
      box.append(missing, split);
      list(left);
      choose(false);
      const row = chosen && rowOf(chosen); // opened by its address: its place in the long list is on the screen too
      if (row && row.scrollIntoView) row.scrollIntoView({block: 'center'});
    });
  }
  function change(_box, parts) {
    wanted = parts;
    if (data) choose(true);
  }
  AC.register('settings', {title: 'Settings', open, change});
}());
