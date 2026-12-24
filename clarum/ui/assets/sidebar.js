const ICONS = {
  panel: '<svg viewBox="0 0 24 24"><rect x="3" y="3" width="18" height="18" rx="2"/><path d="M9 3v18"/></svg>',
  gear: '<svg viewBox="0 0 24 24"><path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/></svg>',
  plus: '<svg viewBox="0 0 24 24"><path d="M5 12h14M12 5v14"/></svg>',
  search: '<svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>',
  chevron: '<svg viewBox="0 0 24 24"><path d="m6 9 6 6 6-6"/></svg>',
  more: '<svg viewBox="0 0 24 24"><circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/></svg>',
  layers: '<svg viewBox="0 0 24 24"><path d="m12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z"/><path d="m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65"/><path d="m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65"/></svg>',
};
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const icon = (name, cls) => { const b = el('button', 'cl-icon ' + (cls || '')); b.innerHTML = ICONS[name]; return b; };

export default function(component) {
  const { data, setTriggerValue, parentElement } = component;
  const st = parentElement.__clState || (parentElement.__clState = { shut: false, searching: false, q: '' });
  const old = parentElement.querySelector('.cl-side');
  if (old) old.remove();
  const root = el('div', 'cl-side');
  parentElement.appendChild(root);
  let menu = null;
  const close = () => { if (menu) { menu.remove(); menu = null; root.querySelectorAll('.menu-open').forEach(x => x.classList.remove('menu-open')); } };

  // top row: brand, then hide-sidebar and settings icons
  const top = el('div', 'cl-top');
  const brand = el('div', 'cl-brand', 'clarum'); brand.title = 'home';
  brand.onclick = () => setTriggerValue('home', Date.now());
  top.appendChild(brand);
  const hide = icon('panel'); hide.title = 'hide sidebar';
  hide.onclick = () => { const b = document.querySelector('[data-testid="stSidebarCollapseButton"] button'); if (b) b.click(); };
  const gear = icon('gear', 'gear'); gear.title = 'settings';
  gear.onclick = () => setTriggerValue('settings', Date.now());
  const me = el('button', 'cl-me', (data.user || '?').slice(0, 1)); me.title = data.user + ' · account';
  me.onclick = () => setTriggerValue('account', Date.now());
  top.append(hide, gear, me);
  root.appendChild(top);

  // menu rows
  const nb = el('div', 'cl-nav new'); nb.innerHTML = ICONS.plus; nb.appendChild(el('span', '', 'new workflow'));
  nb.onclick = () => setTriggerValue('new', Date.now());
  root.appendChild(nb);
  const searchSlot = el('div');
  root.appendChild(searchSlot);
  const mg = el('div', 'cl-nav' + (data.view === 'manage' ? ' on' : '')); mg.innerHTML = ICONS.layers;
  mg.appendChild(el('span', '', 'workflows')); mg.title = 'manage and deploy workflows';
  mg.onclick = () => setTriggerValue('manage', Date.now());
  root.appendChild(mg);

  // recents: a label that folds the list, then the list (it scrolls; the budget row stays at the bottom)
  const label = el('div', 'cl-label' + (st.shut ? ' shut' : ''));
  label.appendChild(el('span', '', 'recents')); label.insertAdjacentHTML('beforeend', ICONS.chevron);
  root.appendChild(label);
  const scroll = el('div', 'cl-scroll');
  root.appendChild(scroll);
  const list = el('div');
  scroll.appendChild(list);

  const openMenu = (it, row, x, y) => {
    close();
    const r = root.getBoundingClientRect();
    row.classList.add('menu-open');
    menu = el('div', 'cl-menu');
    menu.style.left = Math.min(x - r.left, r.width - 152) + 'px';
    menu.style.top = (y - r.top) + 'px';
    for (const [text, action, off] of [['re-check', 'recheck', false], ['skip phase', 'skip', it.complete], ['export', 'export', false]]) {
      const m = el('div', off ? 'off' : '', text);
      if (!off) m.onclick = (e2) => { e2.stopPropagation(); close(); setTriggerValue('action', { id: it.id, action, t: Date.now() }); };
      menu.appendChild(m);
    }
    root.appendChild(menu);
    setTimeout(() => window.addEventListener('click', close, { once: true }), 0);
  };

  const draw = () => {
    list.replaceChildren();
    if (st.shut) return;
    const q = st.q.trim().toLowerCase();
    const items = (data.items || []).filter(it => !q || it.title.toLowerCase().includes(q));
    if (!items.length) list.appendChild(el('div', 'cl-empty', q ? 'no workflow matches' : 'no workflows yet'));
    for (const it of items) {
      const row = el('div', 'cl-item' + (it.id === data.current ? ' sel' : ''));
      row.title = it.title;
      row.appendChild(el('span', 't', it.title));
      row.appendChild(el('span', 'ph' + (it.mine || it.live ? ' live' : ''), it.mine ? 'for you' : it.live ? 'live' : it.phase));
      const more = icon('more', 'more'); more.title = 're-check, skip phase, export';
      more.onclick = (ev) => { ev.stopPropagation(); const b = more.getBoundingClientRect(); openMenu(it, row, b.right - 150, b.bottom + 4); };
      row.appendChild(more);
      row.onclick = () => { close(); setTriggerValue('open', it.id); };
      row.oncontextmenu = (ev) => { ev.preventDefault(); openMenu(it, row, ev.clientX, ev.clientY); };
      list.appendChild(row);
    }
  };

  const drawSearch = () => {
    searchSlot.replaceChildren();
    if (!st.searching) {
      const sb = el('div', 'cl-nav'); sb.innerHTML = ICONS.search; sb.appendChild(el('span', '', 'search'));
      sb.onclick = () => { st.searching = true; drawSearch(); };
      searchSlot.appendChild(sb);
      return;
    }
    const box = el('div', 'cl-search'); box.innerHTML = ICONS.search;
    const inp = el('input'); inp.placeholder = 'search workflows'; inp.value = st.q;
    inp.oninput = () => { st.q = inp.value; if (st.shut) { st.shut = false; label.classList.remove('shut'); } draw(); };
    inp.onkeydown = (e) => { if (e.key === 'Escape') { st.q = ''; st.searching = false; drawSearch(); draw(); } };
    inp.onblur = () => { if (!st.q) { st.searching = false; drawSearch(); } };
    box.appendChild(inp); searchSlot.appendChild(box);
    setTimeout(() => inp.focus(), 0);
  };

  label.onclick = () => { st.shut = !st.shut; label.classList.toggle('shut', st.shut); draw(); };
  drawSearch(); draw();

  // the ivy hangs below the list
  if (data.art) { const ivy = el('div', 'cl-ivy'); ivy.innerHTML = data.art; scroll.appendChild(ivy); }

  // budget row, pinned at the bottom: a ring for the share of the budget spent, the cost, the model
  const f = data.foot || {};
  const foot = el('div', 'cl-foot'); foot.title = 'settings';
  const share = Math.max(0, Math.min(1, f.share || 0)), c = 2 * Math.PI * 9;
  const ring = el('span', 'ring');
  ring.innerHTML = `<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9" stroke="#E4E3DE"/>` +
    `<circle cx="12" cy="12" r="9" stroke="${share >= 1 ? '#C0392B' : '#221FC3'}" stroke-dasharray="${(share * c).toFixed(2)} ${c.toFixed(2)}"/></svg>`;
  const txt = el('div', 'txt');
  txt.append(el('div', 'cost', f.cost || ''), el('div', 'sub', f.sub || ''));
  foot.append(ring, txt);
  foot.onclick = () => setTriggerValue('settings', Date.now());
  root.appendChild(foot);

  window.addEventListener('keydown', (e) => { if (e.key === 'Escape') close(); });
}
