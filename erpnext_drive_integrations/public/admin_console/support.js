// Alerts and support of the admin console: the jobs of that group of the server's job map, so a link stands here only
// when the server gives one to this person. What is not ready says so in words and has no button.
(function () {
  'use strict';
  const AC = window.AdminConsole, el = AC.el, {read, pill} = window.AdminViews;
  const MAP = 'erpnext_drive_integrations.admin_board.console.job_map';

  function job(each) {
    const parts = [el('span', {className: 'ac-row-text'}, el('strong', {textContent: each.title}),
      each.note ? el('span', {className: 'ac-soft', textContent: each.note}) : null),
    each.where === 'key_phone' ? pill('phones', each.badge || 'Only on your key phone') : null, // the words of the start page
    each.where === 'not_ready' ? pill('clock', each.badge || 'Not ready yet', 'ac-warn') : null,
    each.where === 'page' ? pill('page', 'Opens its own page') : null,
    each.where === 'desk' ? pill('desk', 'On the Desk') : null];
    // Only a page of this site, and only one the server gave: never an address of another place.
    const link = ['page', 'desk'].includes(each.where) && /^\/(?![/\\])[^\s\\]*$/.test(each.url || '');
    return el('li', {}, link ? el('a', {className: 'ac-row', href: each.url}, parts, AC.icon('chevron')) : el('div', {className: 'ac-row'}, parts));
  }

  function open(box) {
    const out = el('div', {className: 'av-page'});
    box.append(out);
    read(out, 'Reading the support pages.', () => AC.call(MAP), (found) => {
      const group = found.groups.find((each) => each.id === 'alerts');
      const jobs = group ? group.jobs.filter((each) => each.where !== 'console') : []; // a view of this console: this one
      if (jobs.length) out.append(el('ul', {className: 'ac-card av-list'}, jobs.map(job)));
      else AC.state(out, 'empty', {words: 'Your roles do not open any support page. Ask an admin if you need one.'});
    });
  }
  AC.register('support', {title: 'Support', open});
}());
