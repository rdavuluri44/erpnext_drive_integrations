// The admin console's first view: what needs the admin first, then every admin job in its group and where it is done.
// Counts and the job map only: no names, no amounts. Both answers come from `admin_board.console`.
(function () {
  'use strict';
  const AC = window.AdminConsole, {el, icon, line, button} = AC;
  const API = 'erpnext_drive_integrations.admin_board.console.';
  const STALE_MS = 60000; // back on this page after a minute or more: the counts are read again
  const WHERE = { // the words when the server sends none of its own (`badge`)
    console: ['computer', 'On this page', 'ac-ok'],
    page: ['page', 'Opens its own page', ''],
    desk: ['desk', 'On the Desk', ''],
    key_phone: ['phones', 'Only on your key phone', ''],
    not_ready: ['clock', 'Not ready yet', 'ac-warn'],
  };
  const LINKED = ['console', 'page', 'desk'];

  let last = {};                         // the counts shown before, to let a smaller one settle in

  /** An address of this site or a view of this page; anything else is not made a link. */
  const own = (job) => (job && LINKED.includes(job.where) && /^(#\/|\/(?![/\\])[^\s\\]*$)/.test(job.url || '') ? job.url : null);

  /** How long ago by the server's own two times: '25 min', '19 h', '3 d'; '' when one is missing. */
  function age(then, at) {
    const time = (text) => Date.parse(String(text || '').slice(0, 19).replace(' ', 'T') + 'Z');
    const minutes = Math.floor((time(at) - time(then)) / 60000);
    if (!(minutes >= 0)) return '';
    return minutes < 60 ? minutes + ' min' : minutes < 48 * 60 ? Math.floor(minutes / 60) + ' h' : Math.floor(minutes / 1440) + ' d';
  }

  const pill = (name, words, tone) => el('span', {className: ('ac-pill ' + (tone || '')).trim()}, icon(name), el('span', {textContent: words}));
  const text = (title, more) => el('span', {className: 'ac-row-text'}, el('strong', {textContent: title}),
    more ? el('span', {className: 'ac-soft', textContent: more}) : null);

  function open(box, parts) {
    let groups = null, mapError = null, needs = null, needsRead = 0, asked = 0;
    let chosen = parts;
    const search = el('input', {type: 'search', autocomplete: 'off', maxLength: 100, 'aria-label': 'Search the admin jobs', placeholder: 'Search'});
    const found = el('div', {hidden: true}), normal = el('div', {});
    const needsBox = el('div', {'aria-live': 'polite'}), mapBox = el('div', {});
    const list = el('div', {className: 'ac-list'},
      el('div', {className: 'ac-search'}, icon('search'), search, el('kbd', {textContent: '/', 'aria-hidden': 'true'})), found, normal);
    const detail = el('div', {className: 'ac-detail'});
    const split = el('div', {className: 'ac-split'}, list, detail);
    normal.append(el('section', {className: 'ac-card'}, el('h2', {textContent: 'Needs you'}), needsBox),
      el('section', {className: 'ac-card ac-narrow'}, el('h2', {textContent: 'All admin jobs'}), mapBox)); // wide: on the right
    box.append(split);

    const groupOf = (id) => (groups || []).find((group) => group.id === id);
    /** The job a queue names, and its group. */
    function place(id) {
      for (const group of groups || []) for (const job of group.jobs) if (job.id === id) return {group, job};
      return null;
    }

    // ---------- needs you ----------
    async function readNeeds() {
      const turn = asked += 1;
      if (!needs) AC.state(needsBox, 'reading');
      try {
        const answer = await AC.call(API + 'needs_you');
        if (turn !== asked) return;
        needs = answer;
        needsRead = Date.now();
        drawNeeds();
      } catch (error) {
        if (turn !== asked) return;
        needs = null; // old counts are not left standing as if they were read now
        AC.problem(needsBox, error, readNeeds);
      }
    }
    function drawNeeds() {
      const read = (queue) => typeof queue.count === 'number';
      const oldest = (queue) => String(queue.oldest || '9999');
      const waiting = needs.queues.filter((queue) => read(queue) && queue.count > 0).sort((a, b) => (oldest(a) < oldest(b) ? -1 : oldest(a) > oldest(b) ? 1 : 0));
      const failed = needs.queues.filter((queue) => queue.state === 'failed');
      const nothing = needs.queues.filter((queue) => read(queue) && queue.count === 0);
      // One that is neither is not set up here, or not for this person: it is not shown, and never called a failure.
      const all = !waiting.length && !failed.length && nothing.length > 0;
      needsBox.replaceChildren(
        ...(all ? [line('check', 'Nothing waits for you.', 'ac-ok ac-calm')] : []),
        ...(!all && !waiting.length && !failed.length && !nothing.length ? [line('lock', 'Your roles do not show you any waiting list here.')] : []),
        ...waiting.map(waits),
        ...failed.map((queue) => el('div', {className: 'ac-row'}, icon(iconOf(queue)), text(queue.title),
          pill('warning', 'Could not be read', 'ac-warn'), button('Try again', readNeeds))),
        ...(all ? [] : nothing.map((queue) => el('p', {className: 'ac-none ac-soft'}, el('span', {textContent: queue.title}), el('span', {textContent: 'None waiting'})))),
        el('div', {className: 'ac-foot'}, el('span', {className: 'ac-soft', textContent: needs.read_at ? 'As of ' + AC.date(needs.read_at) : ''}),
          button('Read it again', readNeeds)));
      mark();
      last = Object.fromEntries(needs.queues.filter(read).map((queue) => [queue.id, queue.count]));
    }
    function iconOf(queue) { // the icon of the group its job is in; that of Approvals has a tick, which says done here
      const at = place(queue.job);
      if (at && at.group.id === 'approvals') return 'problem';
      return at ? at.group.id : 'alerts';
    }
    function waits(queue) {
      const at = place(queue.job), direct = at && own(at.job);
      const old = age(queue.oldest, needs.read_at);
      const words = [AC.number(queue.count) + ' waiting', queue.critical > 0 ? AC.number(queue.critical) + ' critical' : '', old ? 'oldest ' + old : ''];
      const mark = pill(queue.critical > 0 ? 'warning' : 'clock', words.filter(Boolean).map((each) => each.replaceAll(' ', '\u00a0')).join(' · '), queue.critical > 0 ? 'ac-bad' : 'ac-warn');
      if (last[queue.id] > queue.count) mark.classList.add('ac-fewer');
      const parts = [icon(iconOf(queue)), text(queue.title), mark];
      if (!at) return el('div', {className: 'ac-row'}, ...parts); // the map did not come, or this person has no such job
      return el('a', {className: 'ac-row', href: direct || `#/home/${encodeURIComponent(at.group.id)}/${encodeURIComponent(at.job.id)}`}, ...parts, icon('chevron'));
    }

    // ---------- every admin job ----------
    async function readMap() {
      mapError = null;
      AC.state(mapBox, 'reading');
      drawDetail();
      try {
        groups = (await AC.call(API + 'job_map')).groups;
      } catch (error) {
        mapError = error;
        AC.problem(mapBox, error, readMap);
        drawDetail();
        return;
      }
      mapBox.replaceChildren(...groups.map((group) => groupRow(group)));
      if (needs) drawNeeds(); // its rows can now lead somewhere
      drawDetail();
      if (search.value) filter();
    }
    const groupRow = (group, card) => el('a', {className: card ? 'ac-row ac-group' : 'ac-row', href: '#/home/' + encodeURIComponent(group.id)},
      el('span', {className: 'ac-tile'}, icon(group.id)), text(group.title, group.subtitle),
      card ? el('span', {className: 'ac-soft', textContent: group.jobs.length === 1 ? '1 job' : AC.number(group.jobs.length) + ' jobs'}) : icon('chevron'));
    /** The row of "Needs you" whose job is open beside it, and the row of its group. */
    function mark() {
      const here = ['#/home/' + chosen.map(encodeURIComponent).join('/'), '#/home/' + encodeURIComponent(chosen[0])];
      for (const row of [...needsBox.querySelectorAll('a.ac-row'), ...mapBox.querySelectorAll('a.ac-row')]) {
        if (here.includes(row.getAttribute('href'))) row.setAttribute('aria-current', 'true');
        else row.removeAttribute('aria-current');
      }
    }
    function jobRow(job, marked, more) {
      const url = own(job), [name, words, tone] = WHERE[job.where] || WHERE.not_ready;
      const row = [text(job.title, more || job.note), pill(name, job.badge || words, tone)];
      return url ? el('a', {className: 'ac-row', href: url, 'aria-current': marked ? 'true' : null}, ...row, icon('chevron'))
        : el('div', {className: 'ac-row', 'data-marked': marked ? '1' : null}, ...row);
    }
    function drawDetail() {
      const group = groupOf(chosen[0]);
      split.toggleAttribute('data-open', Boolean(chosen.length));
      mark();
      const back = el('a', {className: 'ac-button ac-up', href: '#/'}, icon('back'), el('span', {textContent: 'Back'}));
      const wait = el('div', {});
      const waiting = () => (mapError ? AC.problem(wait, mapError, readMap) : AC.state(wait, 'reading'));
      if (group) {
        detail.replaceChildren(back, el('section', {className: 'ac-card'},
          el('div', {className: 'ac-title'}, el('span', {className: 'ac-tile'}, icon(group.id)),
            el('div', {}, el('h2', {textContent: group.title, tabIndex: -1}), group.subtitle ? el('p', {className: 'ac-soft', textContent: group.subtitle}) : null)),
          ...group.jobs.map((job) => jobRow(job, job.id === chosen[1]))));
      } else if (chosen.length && groups) {
        detail.replaceChildren(back, el('div', {className: 'ac-card ac-state'}, line('warning', 'This job was not found. The address may be old. Pick a job from the list.', 'ac-warn')));
      } else if (chosen.length) {
        detail.replaceChildren(back, wait);
        waiting();
      } else {
        if (groups) wait.replaceChildren(el('div', {className: 'ac-groups'}, ...groups.map((each) => groupRow(each, true))));
        else waiting();
        detail.replaceChildren(el('section', {}, el('h2', {className: 'ac-heading', textContent: 'All admin jobs'}), wait,
          el('p', {className: 'ac-keys ac-soft', 'aria-hidden': 'true'}, el('kbd', {textContent: '/'}), ' Search ', el('kbd', {textContent: 'Enter'}), ' Open ', el('kbd', {textContent: 'Esc'}), ' Back')));
      }
    }

    // ---------- search ----------
    function filter() {
      const words = search.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
      found.hidden = !words.length;
      normal.hidden = Boolean(words.length);
      if (!words.length) { found.replaceChildren(); return; }
      if (!groups) {
        if (mapError) AC.problem(found, mapError, readMap); else AC.state(found, 'reading');
        return;
      }
      const has = (...texts) => { const all = texts.join(' ').toLowerCase(); return words.every((word) => all.includes(word)); };
      const hits = [];
      for (const group of groups) {
        if (has(group.title, group.subtitle)) {
          hits.push(groupRow(group));
        }
        for (const job of group.jobs) if (has(job.title, job.note, group.title)) hits.push(jobRow(job, false, group.title));
      }
      found.replaceChildren(hits.length ? el('section', {className: 'ac-card'}, el('h2', {textContent: 'Found'}), ...hits)
        : el('div', {className: 'ac-card ac-state'}, line('search', 'Nothing found. Try another word.')));
    }
    search.addEventListener('input', filter);

    const seen = () => { if (document.visibilityState === 'visible' && needs && Date.now() - needsRead > STALE_MS) readNeeds(); };
    document.addEventListener('visibilitychange', seen);
    readMap();
    readNeeds();
    view.change = (_box, next) => {
      chosen = next;
      drawDetail();
      if (!chosen.length) return;
      const title = detail.querySelector('h2');
      if (title) title.focus({preventScroll: true});
      if (matchMedia('(max-width: 839.98px)').matches) window.scrollTo(0, 0);
    };
    return () => { asked += 1; view.change = null; document.removeEventListener('visibilitychange', seen); };
  }

  const view = {title: 'Admin', nav: 'Home', open};
  AC.register('home', view);
}());
