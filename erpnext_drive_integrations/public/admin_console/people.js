// The people of the admin console, read only: name, roles, access on or off. The sign-in name is never shown, as on the
// phone. A role or an account is changed in the app on the admin's key phone, so there is no button here.
(function () {
  'use strict';
  const AC = window.AdminConsole, el = AC.el, {read, pill, search} = window.AdminViews;
  const LIST = 'erpnext_drive_integrations.custom_hr.api.computer_list';
  const SAY = {
    reading: 'Reading the people.',
    phone: 'To change a role or an account, do this in the app on your key phone.',
    nothing: 'Nobody found.',
  };

  const person = (each) => el('li', {className: 'av-entry'}, el('h3', {textContent: each.full_name || 'Name not known'}),
    el('p', {textContent: (each.roles.length ? 'Roles: ' + each.roles.join(', ') : 'No roles') + (each.own ? '. This is you' : '')}),
    each.enabled ? pill('check', 'Company system access on', 'ac-ok') : pill('stop', 'Company system access off'));

  function open(box) {
    const out = el('div', {});
    const field = el('input', {type: 'search', maxLength: 100, autocomplete: 'off', placeholder: 'Search by name', 'aria-label': 'Search by name'});
    const find = () => read(out, SAY.reading, () => AC.call(LIST, {list_name: 'people', search: field.value.trim()}), (found) => {
      if (!found.items.length) { AC.state(out, 'empty', {words: SAY.nothing, icon: 'search'}); return; }
      if (found.count >= found.limit) {
        out.append(el('p', {className: 'av-above', textContent: 'Only the first ' + AC.number(found.limit) + ' are shown. Search by name to find someone.'}));
      }
      out.append(el('ul', {className: 'ac-card av-list'}, found.items.map(person)));
    });
    box.append(el('div', {className: 'av-page'}, el('div', {className: 'av-above'}, AC.line('phones', SAY.phone)),
      el('form', {className: 'av-find', onsubmit: (event) => { event.preventDefault(); find(); }}, search(field),
        el('button', {className: 'ac-button', textContent: 'Search'})), out));
    find();
  }
  AC.register('people', {title: 'People', open});
}());
