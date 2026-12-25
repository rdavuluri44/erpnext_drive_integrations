// The change history of the admin console: what changed, who did it, when and why. Nothing here changes anything: "Change
// back" goes to the page where a new change is started, filled in with the old value, and only the key phone confirms it.
(function () {
  'use strict';
  const AC = window.AdminConsole, el = AC.el, {read, changeUrl, pill, search} = window.AdminViews;
  const HISTORY = 'erpnext_drive_integrations.admin_board.console_history.history';
  const SAY = {
    reading: 'Reading the history.',
    nothing: 'No change found.',
    further: 'No change found among the newest ones. There may be older ones.',
    one: 'Only the changes of one setting are shown.',
    gaps: 'These keep no change history of their own',
  };
  const TABS = [['all', 'All'], ['setting', 'Settings'], ['person', 'People'], ['site', 'Sites']];
  const text = (value) => String(value).trim().split('\n').join(', ') || 'Not set';
  const known = (value) => value !== null && value !== undefined;

  /** One change. What the server does not know (a value, a reason) is left out; so is a title that stands above it (`under`). */
  function entry(item, under) {
    const values = [item.before, item.after].filter(known).map(text).join(' -> ');
    return el('li', {className: 'av-entry'},
      el('p', {className: 'av-meta ac-soft'}, el('span', {textContent: AC.date(item.at)}), item.source ? pill('history', item.source) : null),
      item.title === under ? null : el('h3', {textContent: item.title}),
      values ? el('p', {className: 'av-diff', textContent: values}) : null,
      el('p', {textContent: [item.by ? 'By ' + item.by : '', item.reason || ''].filter(Boolean).join(' · ')}),
      item.undo ? el('a', {className: 'ac-button', href: changeUrl(item.undo.page, item.undo.key, item.undo.value ?? '')},
        AC.icon('undo'), 'Change back') : null);
  }

  /** The changes found, page by page, and at the end the records that keep no history. */
  function results(box, args) {
    read(box, SAY.reading, () => AC.call(HISTORY, args), (first) => {
      const none = el('div', {}), list = el('ul', {className: 'ac-card av-list'}), more = el('div', {className: 'av-more'});
      const add = (found) => { // a page may be empty and still have older ones after it
        list.append(...found.items.map((item) => entry(item)));
        list.hidden = !list.firstChild;
        none.hidden = !list.hidden;
        AC.state(none, 'empty', {words: found.next ? SAY.further : SAY.nothing, icon: 'search'});
        if (found.next) {
          more.replaceChildren(AC.button('Show older changes', () => read(more, SAY.reading,
            () => AC.call(HISTORY, Object.assign({}, args, {cursor: found.next})), add)));
        }
      };
      box.append(none, list, more);
      add(first);
      if ((first.gaps || []).length) {
        box.append(el('section', {className: 'ac-card av-gaps'}, el('h2', {textContent: SAY.gaps}),
          el('ul', {className: 'av-notes'}, first.gaps.map((gap) => el('li', {}, el('strong', {textContent: gap.what}), ': ' + gap.why)))));
      }
    });
  }

  function open(box, parts) {
    const out = el('div', {});
    if (parts.length > 1) { // one setting's own history
      box.append(el('div', {className: 'av-page'}, el('p', {className: 'av-above', textContent: SAY.one}),
        el('div', {className: 'ac-buttons av-chips'},
          el('a', {className: 'ac-button', href: '#/settings/' + parts.slice(0, 2).map(encodeURIComponent).join('/')}, AC.icon('back'), 'Back to settings'),
          el('a', {className: 'ac-button', href: '#/history'}, 'All changes')), out));
      results(out, {scope: 'setting', ref: parts.slice(0, 2).join('.')});
      return;
    }
    let scope = 'all';
    const field = el('input', {type: 'search', maxLength: 100, autocomplete: 'off', placeholder: 'Search the history', 'aria-label': 'Search the history'});
    const find = () => results(out, Object.assign({scope}, field.value.trim() ? {search: field.value.trim()} : {}));
    const tabs = TABS.map(([id, title]) => el('button', {type: 'button', className: 'av-chip', 'aria-pressed': String(id === scope), onclick: () => {
      scope = id;
      tabs.forEach((tab, at) => tab.setAttribute('aria-pressed', String(TABS[at][0] === id)));
      find();
    }}, title));
    box.append(el('div', {className: 'av-page'}, el('div', {className: 'av-chips'}, tabs),
      el('form', {className: 'av-find', onsubmit: (event) => { event.preventDefault(); find(); }}, search(field),
        el('button', {className: 'ac-button', textContent: 'Search'})), out));
    find();
  }

  /** The last three changes of one setting, for the settings view. */
  window.AdminViews.recent = (box, item) => read(box, SAY.reading,
    () => AC.call(HISTORY, {scope: 'setting', ref: item.page + '.' + item.key}), (found) => {
      box.append(found.items.length ? el('ul', {className: 'av-list'}, found.items.slice(0, 3).map((each) => entry(each, item.label))) : el('p', {textContent: found.next ? SAY.further : SAY.nothing}),
        el('a', {className: 'ac-button', textContent: 'See history',
          href: '#/history/' + [item.page, item.key].map(encodeURIComponent).join('/')}));
    });
  AC.register('history', {title: 'History', open});
}());
