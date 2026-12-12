// The Web app's tiles (P219): built from config.js with text nodes only (no HTML from the settings).
(() => {
  const sites = ((window.TCWEB || {}).sites || []);
  const box = document.getElementById('tiles');
  if (!sites.length) {
    const p = document.createElement('p');
    p.className = 'empty';
    p.textContent = 'No sites are set up for this thin client.';
    box.append(p);
    return;
  }
  for (const site of sites) {
    const a = document.createElement('a');
    a.className = 'tile';
    a.href = site.url;
    const icon = document.createElement('div');
    icon.className = 'icon';
    if (site.icon && /^data:image\//.test(site.icon)) {
      const img = document.createElement('img');
      img.src = site.icon;
      img.alt = '';
      icon.append(img);
    } else {
      icon.textContent = (site.name || '?').trim().charAt(0).toUpperCase();
    }
    const name = document.createElement('div');
    name.className = 'name';
    name.textContent = site.name;
    a.append(icon, name);
    box.append(a);
  }
})();
