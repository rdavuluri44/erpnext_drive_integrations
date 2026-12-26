// P374 (owner, 26 December 2026; CONTRACT section 16): uploads and downloads per site, in every frame of a site's page
// (the extension's own isolated world, from the document's start, before the page's scripts). The background says
// what the window's site may do ({site, upload, download}); until it answers, nothing is allowed.
//
// Uploads off for the site:
//   the file chooser: a click on a file box (a label's or the page's own click included) does not open it; a file
//     picked anyway (the page's showPicker) is taken out of the box before the page hears of it;
//   a file dropped: the page never sees the drag, and the drop does nothing;
//   a file pasted: the page never sees the paste, and nothing is pasted.
//   The Desk is told "upload-off" (the background adds the site).
// Uploads on: a file picked, dropped or pasted (and taken by the page) is told to the Desk as "uploaded" with its name
//   and size only.
// Downloads off: Ctrl+S (save page) does nothing and the Desk is told "download-off"; the downloads themselves are
//   checked in the background, printing is off for every site.
// Listeners on the window in the capture phase run before any of the page's own. A file box inside a closed shadow
// root is not seen here (its events are retargeted); the background's download check and the policy do not depend on
// this script. Written with AI assistance (Claude).
(() => {
  const ASK_AGAIN_MS = 30000;   // the sites can change while a page is open (thinclient-settings, every minute)
  const FILES_MAX = 10;         // files told per action
  let may = {site: '', upload: false, download: false};

  const send = (msg, done) => {
    try {
      chrome.runtime.sendMessage(msg, (answer) => { void chrome.runtime.lastError; if (done) done(answer); });
    } catch (e) { /* the extension was reloaded: nothing to tell */ }
  };
  const ask = () => send({cmd: 'files'}, (answer) => {
    if (answer && typeof answer.upload === 'boolean' && typeof answer.download === 'boolean') may = answer;
  });
  ask();
  setTimeout(ask, 1000);        // the site's window may be adopted a moment after its first page
  setInterval(ask, ASK_AGAIN_MS);

  const stop = (e) => { e.preventDefault(); e.stopImmediatePropagation(); };
  const first = (e) => (typeof e.composedPath === 'function' && e.composedPath()[0]) || e.target;
  const isFileBox = (el) => !!el && el.tagName === 'INPUT' && String(el.type || '').toLowerCase() === 'file';
  const list = (files) => Array.from(files || []).slice(0, FILES_MAX)
    .map((f) => ({name: String((f && f.name) || ''), size: Number((f && f.size) || 0)}));
  const filesOf = (dt) => {
    if (!dt) return [];
    const out = Array.from(dt.files || []);
    if (!out.length) {
      for (const item of Array.from(dt.items || [])) {
        if (item && item.kind === 'file' && typeof item.getAsFile === 'function') {
          const f = item.getAsFile();
          if (f) out.push(f);
        }
      }
    }
    return out;
  };
  const carriesFiles = (dt) => !!dt && (Array.from(dt.types || []).includes('Files') || filesOf(dt).length > 0);
  const uploadOff = () => send({cmd: 'upload-off'});
  // Told only when the page took the files (it cancelled the drop or the paste), or they went into a file box.
  const toldLater = (e, files, box) => {
    if (!files.length) return;
    setTimeout(() => { if (box || e.defaultPrevented) send({cmd: 'uploaded', files}); }, 0);
  };

  // The file chooser.
  window.addEventListener('click', (e) => {
    if (may.upload || !isFileBox(first(e))) return;
    stop(e);
    uploadOff();
  }, true);
  const picked = (e) => {
    const box = first(e);
    if (!isFileBox(box) || !box.files || !box.files.length) return;
    if (!may.upload) {
      try { box.value = ''; } catch (x) { /* nothing else to do */ }
      stop(e);
      uploadOff();
      return;
    }
    if (e.type === 'change') send({cmd: 'uploaded', files: list(box.files)});
  };
  window.addEventListener('input', picked, true);
  window.addEventListener('change', picked, true);

  // A file dragged in.
  for (const type of ['dragenter', 'dragover']) {
    window.addEventListener(type, (e) => {
      if (may.upload || !carriesFiles(e.dataTransfer)) return;
      stop(e);       // the page never sees it; the drop below is ours
    }, true);
  }
  window.addEventListener('drop', (e) => {
    if (!carriesFiles(e.dataTransfer)) return;
    if (!may.upload) {
      stop(e);       // cancelled: not into a file box, not opened as a page
      uploadOff();
      return;
    }
    toldLater(e, list(filesOf(e.dataTransfer)), isFileBox(first(e)));
  }, true);

  // A file pasted (a copied picture or file).
  window.addEventListener('paste', (e) => {
    const files = filesOf(e.clipboardData);
    if (!files.length) return;
    if (!may.upload) {
      stop(e);
      uploadOff();
      return;
    }
    toldLater(e, list(files), false);
  }, true);

  // Save page (Ctrl+S, Ctrl+Shift+S).
  window.addEventListener('keydown', (e) => {
    if (may.download || !e.isTrusted || !e.ctrlKey || e.altKey || e.metaKey || e.code !== 'KeyS') return;
    stop(e);
    if (!e.repeat) send({cmd: 'download-off'});
  }, true);
})();
