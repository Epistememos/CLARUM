"""Two small interactive components (Streamlit components v2, inline JS, no external libraries).

* session_list: Claude-style sidebar: brand row with hide and settings icons, new workflow, search,
  recents (click opens; the ··· button or a right-click opens re-check / skip phase / export) and a budget row.
* force_graph: Obsidian-style 3D force-directed graph (drag to turn, drag a node to move it,
  scroll to zoom, hover highlights neighbours). A click focuses a node: it moves to the middle of a flat
  map with its neighbours around it, each line named by its relationship, and is reported to Python. Drawn on a canvas with
  its own small perspective projection, so no 3D library is needed.

All text coming from sessions or the model is inserted with textContent / canvas fillText,
never as HTML.
"""
from __future__ import annotations

import streamlit as st

from . import art

INK = art.INK
BG = art.BG
ACCENT = art.ACCENT
PANEL = "#EDEDE9"  # hover and selection in the sidebar
SANS = '"Inter Tight", "Inter", "Segoe UI", sans-serif'

# ---- sidebar: brand row with icons, menu rows, recents, budget row (Claude-style) ----------------

_LIST_CSS = f"""
.cl-side {{ position: relative; display: flex; flex-direction: column; height: calc(100vh - 1.3rem); font-family: {SANS};
  color: {INK}; letter-spacing: -.005em; text-transform: lowercase; user-select: none; font-size: 13.5px; }}
.cl-side svg {{ width: 17px; height: 17px; fill: none; stroke: currentColor; stroke-width: 1.7; stroke-linecap: round;
  stroke-linejoin: round; flex: none; }}
.cl-top {{ display: flex; align-items: center; gap: 2px; padding: 0 2px 10px 6px; }}
.cl-brand {{ font-size: 21px; font-weight: 500; letter-spacing: -.045em; color: #000; text-transform: uppercase; line-height: 1;
  cursor: pointer; margin-right: auto; }}
.cl-brand:hover {{ color: {ACCENT}; }}
.cl-icon {{ display: inline-flex; align-items: center; justify-content: center; width: 30px; height: 30px; border-radius: 6px;
  color: {INK}; cursor: pointer; background: transparent; border: none; padding: 0; }}
.cl-icon:hover {{ background: {PANEL}; }}
.cl-icon.gear:hover {{ color: {ACCENT}; }}
.cl-nav {{ display: flex; align-items: center; gap: 10px; padding: 7px 8px; border-radius: 6px; cursor: pointer; }}
.cl-nav:hover {{ background: {PANEL}; }}
.cl-nav.new {{ background: {PANEL}; font-weight: 500; }}
.cl-nav.new:hover {{ background: #E4E3DE; }}
.cl-nav .key {{ margin-left: auto; font-size: 11px; color: #8A8984; }}
.cl-nav.on {{ background: #fff; box-shadow: inset 2px 0 0 {ACCENT}; }}
.cl-search {{ display: flex; align-items: center; gap: 10px; padding: 4px 8px; border-radius: 6px; background: #fff;
  box-shadow: inset 0 0 0 1px {INK}; }}
.cl-search input {{ flex: 1; min-width: 0; border: none; outline: none; background: transparent; font: inherit; color: {INK};
  padding: 3px 0; text-transform: lowercase; }}
.cl-label {{ display: flex; align-items: center; gap: 4px; margin: 16px 0 4px 8px; font-size: 11px; font-weight: 500; color: #8A8984;
  text-transform: uppercase; letter-spacing: .01em; cursor: pointer; width: max-content; }}
.cl-label svg {{ width: 13px; height: 13px; transition: transform .15s; }}
.cl-label.shut svg {{ transform: rotate(-90deg); }}
.cl-scroll {{ flex: 1 1 auto; min-height: 0; overflow-y: auto; margin: 0 -4px; padding: 0 4px; }}
.cl-item {{ position: relative; display: flex; align-items: center; gap: 6px; padding: 6px 8px; border-radius: 6px; cursor: pointer; }}
.cl-item:hover {{ background: {PANEL}; }}
.cl-item.sel {{ background: #fff; box-shadow: inset 2px 0 0 {ACCENT}; }}
.cl-item .t {{ flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.cl-item .ph {{ font-size: 10.5px; color: #8A8984; white-space: nowrap; }}
.cl-item .ph.live {{ color: {ACCENT}; }}
.cl-item .more {{ display: none; width: 22px; height: 22px; margin: -3px -4px -3px 0; }}
.cl-item:hover .ph, .cl-item.menu-open .ph {{ display: none; }}
.cl-item:hover .more, .cl-item.menu-open .more {{ display: inline-flex; }}
.cl-item .more:hover {{ background: #E4E3DE; }}
.cl-empty {{ font-size: 12.5px; color: #8A8984; margin: 4px 8px; }}
.cl-ivy {{ text-align: center; padding: 18px 0 8px 0; line-height: 0; opacity: .9; }}
.cl-foot {{ display: flex; align-items: center; gap: 10px; padding: 10px 6px 2px 6px; margin-top: 6px; border-top: 1px solid #E4E3DE;
  cursor: pointer; border-radius: 0 0 6px 6px; }}
.cl-foot:hover .cost {{ color: {ACCENT}; }}
.cl-foot .ring {{ width: 26px; height: 26px; }}
.cl-foot .ring svg {{ width: 26px; height: 26px; stroke-width: 2.6; transform: rotate(-90deg); }}
.cl-foot .txt {{ flex: 1; min-width: 0; line-height: 1.25; }}
.cl-foot .cost {{ font-weight: 500; }}
.cl-foot .sub {{ font-size: 11px; color: #8A8984; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.cl-menu {{ position: absolute; z-index: 10; min-width: 150px; background: #0B0B0A; color: #F7F7F7; border-radius: 6px; padding: 4px;
  box-shadow: 0 6px 20px rgba(0,0,0,.18); }}
.cl-menu div {{ padding: 6px 10px; border-radius: 4px; cursor: pointer; font-size: 12.5px; }}
.cl-menu div:hover {{ background: {ACCENT}; }}
.cl-menu div.off {{ opacity: .35; cursor: default; }}
.cl-menu div.off:hover {{ background: transparent; }}
"""

_LIST_JS = r"""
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
  top.append(hide, gear);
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
      row.appendChild(el('span', 'ph' + (it.live ? ' live' : ''), it.live ? 'live' : it.phase));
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
"""

_session_list = st.components.v2.component("clarum_session_list", css=_LIST_CSS, js=_LIST_JS)


def session_list(items: list[dict], current: str | None, foot: dict, art_svg: str = "", view: str = "", key: str = "sessions"):
    """Claude-style sidebar. Returns triggers: home, manage, open (id), new, action ({id, action}), settings."""
    return _session_list(data={"items": items, "current": current, "foot": foot, "art": art_svg, "view": view}, key=key,
                         on_open_change=lambda: None, on_action_change=lambda: None, on_new_change=lambda: None,
                         on_settings_change=lambda: None, on_home_change=lambda: None, on_manage_change=lambda: None)


# ---- force graph ----------------------------------------------------------------------------

_GRAPH_CSS = f"""
.cl-graph {{ position: relative; width: 100%; border: 1px solid #E4E3DE; overflow: hidden; background: {BG}; }}
.cl-focusbar {{ position: absolute; top: 10px; left: 12px; right: 12px; display: none; align-items: baseline; gap: 10px;
  font-family: {SANS}; text-transform: lowercase; pointer-events: none; }}
.cl-focusbar .nm {{ font-size: 15px; font-weight: 500; letter-spacing: -.02em; color: #000; }}
.cl-focusbar .in {{ font-size: 11.5px; color: #8A8984; }}
.cl-focusbar button {{ margin-left: auto; pointer-events: auto; border: none; border-radius: 999px; background: #000; color: #fff;
  font: inherit; font-size: 12px; font-weight: 500; padding: 4px 12px; cursor: pointer; }}
.cl-focusbar button:hover {{ background: {ACCENT}; }}
.cl-graph canvas {{ display: block; cursor: grab; }}
"""

_GRAPH_JS = """
export default function(component) {
  const { data, setTriggerValue, parentElement } = component;
  if (parentElement.__clStop) parentElement.__clStop();
  const prev = parentElement.querySelector('.cl-graph');
  if (prev) prev.remove();

  const C = data.colors, H = data.height || 560, dpr = window.devicePixelRatio || 1;
  const still = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  const wrap = document.createElement('div'); wrap.className = 'cl-graph';
  const canvas = document.createElement('canvas'); wrap.appendChild(canvas);
  parentElement.appendChild(wrap);
  const ctx = canvas.getContext('2d');
  let W = 800;
  const resize = () => {
    W = wrap.clientWidth || 800;
    canvas.width = W * dpr; canvas.height = H * dpr;
    canvas.style.width = W + 'px'; canvas.style.height = H + 'px';
  };
  resize();

  // ---- graph and a 3D force layout ----
  const nodes = data.nodes.map(n => ({ ...n }));
  const idx = new Map(nodes.map((n, i) => [n.id, i]));
  const links = data.links.filter(l => idx.has(l.source) && idx.has(l.target) && l.source !== l.target)
                          .map(l => ({ ...l, s: idx.get(l.source), t: idx.get(l.target) }));
  nodes.forEach(n => { n.deg = 0; n.nb = new Set(); });
  links.forEach(l => { nodes[l.s].deg++; nodes[l.t].deg++; nodes[l.s].nb.add(l.t); nodes[l.t].nb.add(l.s); });
  const hash = (s) => { let x = 2166136261; for (const c of s) { x ^= c.charCodeAt(0); x = Math.imul(x, 16777619); } return (x >>> 0) / 4294967295; };
  const asset = (n) => n.kind === 'entity' || n.kind === 'category';
  const big = (n) => asset(n) || n.kind === 'rulebook';
  nodes.forEach(n => {  // stable start on a sphere, from the id: the same graph always settles the same way
    const th = hash(n.id) * 6.283, ph = Math.acos(2 * hash(n.id + '~') - 1), r = 40 + hash(n.id + '#') * 200;
    n.x = r * Math.sin(ph) * Math.cos(th); n.y = r * Math.sin(ph) * Math.sin(th); n.z = r * Math.cos(ph);
    n.vx = n.vy = n.vz = 0;
    n.r = n.kind === 'category' ? 9 + Math.min(9, n.deg * 0.8) : n.kind === 'entity' ? 6 + Math.min(8, n.deg * 0.6)
        : n.kind === 'rulebook' ? 7 : 2.5 + Math.min(4, Math.sqrt(n.deg) * 1.1);
  });

  let alpha = 1, drag = null, dragZ = 0, hover = null, raf = 0, dirty = true, auto = !still;
  const tick = () => {
    const N = nodes.length;
    for (let i = 0; i < N; i++) {
      const a = nodes[i];
      for (let j = i + 1; j < N; j++) {
        const b = nodes[j];
        let dx = a.x - b.x, dy = a.y - b.y, dz = a.z - b.z;
        const d2 = dx * dx + dy * dy + dz * dz + 0.01;
        if (d2 > 640000) continue;
        const d = Math.sqrt(d2), f = ((asset(a) || asset(b)) ? 4200 : 2000) / d2 * alpha;  // 3D needs more push than 2D
        dx /= d; dy /= d; dz /= d;
        a.vx += dx * f; a.vy += dy * f; a.vz += dz * f; b.vx -= dx * f; b.vy -= dy * f; b.vz -= dz * f;
      }
    }
    for (const l of links) {
      const a = nodes[l.s], b = nodes[l.t];
      const dx = b.x - a.x, dy = b.y - a.y, dz = b.z - a.z, d = Math.sqrt(dx * dx + dy * dy + dz * dz) || 1;
      const rest = l.type === 'kind_of' ? 90 : (asset(a) || asset(b)) ? 110 : 60, f = 0.05 * alpha * (d - rest) / d;
      a.vx += dx * f; a.vy += dy * f; a.vz += dz * f; b.vx -= dx * f; b.vy -= dy * f; b.vz -= dz * f;
    }
    for (const n of nodes) {
      n.vx -= n.x * 0.002 * alpha; n.vy -= n.y * 0.002 * alpha; n.vz -= n.z * 0.002 * alpha;
      if (n === drag) { n.vx = n.vy = n.vz = 0; continue; }
      n.vx *= 0.55; n.vy *= 0.55; n.vz *= 0.55; n.x += n.vx; n.y += n.vy; n.z += n.vz;
    }
    alpha *= 0.985;
  };
  for (let i = 0; i < 320; i++) tick();

  // ---- camera: turn (yaw, pitch) around the graph's centre, perspective, zoom and pan in screen space ----
  const YAW = 0.6, PITCH = -0.32;
  let yaw = YAW, pitch = PITCH, zoom = 1, tx = 0, ty = 0, cx = 0, cy = 0, cz = 0, R = 200, D = 640;
  const fit = () => {
    if (!nodes.length) return;
    cx = cy = cz = 0;
    for (const n of nodes) { cx += n.x; cy += n.y; cz += n.z; }
    cx /= nodes.length; cy /= nodes.length; cz /= nodes.length;
    // fit to where most nodes are (90th percentile), not to one straggler; the same whichever way it is turned
    const dist = nodes.map(n => Math.hypot(n.x - cx, n.y - cy, n.z - cz)).sort((a, b) => a - b);
    R = Math.max(60, dist[dist.length - 1]);
    const R90 = Math.max(50, dist[Math.floor((dist.length - 1) * 0.9)]);
    D = R * 3.2;
    zoom = Math.min(W * 0.4, H * 0.45) / (R90 * 1.25);
    tx = -Math.min(60, W * 0.05); ty = 0;  // a little left of centre: labels run to the right
  };
  fit();

  let cyw, syw, cp, sp;
  const project = () => {
    cyw = Math.cos(yaw); syw = Math.sin(yaw); cp = Math.cos(pitch); sp = Math.sin(pitch);
    for (const n of nodes) {
      const x = n.x - cx, y = n.y - cy, z = n.z - cz;
      const x1 = x * cyw + z * syw, z1 = -x * syw + z * cyw;
      const y2 = y * cp - z1 * sp, z2 = y * sp + z1 * cp;
      const f = D / Math.max(D + z2, 1);
      n.sx = W / 2 + tx + x1 * f * zoom; n.sy = H / 2 + ty + y2 * f * zoom; n.sz = z2; n.sf = f;
      n.rs = Math.max(1.2, n.r * f * zoom);
      n.fade = 1 - 0.62 * Math.min(1, Math.max(0, (z2 + R) / (2 * R)));  // far side dimmer
    }
  };
  const unproject = (sx, sy, z2) => {  // screen point at a given depth -> world position
    const f = D / Math.max(D + z2, 1);
    const x1 = (sx - W / 2 - tx) / (f * zoom), y2 = (sy - H / 2 - ty) / (f * zoom);
    const y = y2 * cp + z2 * sp, z1 = -y2 * sp + z2 * cp;
    return [x1 * cyw - z1 * syw + cx, y + cy, x1 * syw + z1 * cyw + cz];
  };

  // ---- focus: a click lays the node out flat in the middle, its neighbours in a ring, each line named ----
  const sig = nodes.map(n => n.id).join('|');  // another graph in the same place starts fresh
  if (!parentElement.__clKeep || parentElement.__clKeep.sig !== sig) parentElement.__clKeep = { sig };
  const keep = parentElement.__clKeep;  // survives the rerun each click causes
  let mode = '3d', fidx = -1, lay = new Map(), rel = new Map(), from = null, t0 = 0;
  const T = still ? 1 : 420, ease = (x) => 1 - Math.pow(1 - x, 3);
  const words = (s) => String(s || '').replace(/_/g, ' ');
  const layout = (fi) => {  // neighbours on a ring around the centre, the same relationship side by side
    rel = new Map();
    for (const l of links) {
      if (l.s !== fi && l.t !== fi) continue;
      const o = l.s === fi ? l.t : l.s;
      if (!rel.has(o)) rel.set(o, []);
      rel.get(o).push({ type: words(l.type), out: l.s === fi });
    }
    const nb = [...rel.keys()].sort((a, b) => {
      const ka = rel.get(a)[0].type, kb = rel.get(b)[0].type;
      return ka < kb ? -1 : ka > kb ? 1 : nodes[a].label.localeCompare(nodes[b].label);
    });
    const m = new Map([[fi, [W / 2, H / 2]]]), k = nb.length, two = k > 18;
    nb.forEach((j, i) => {
      const a = -Math.PI / 2 + i * 2 * Math.PI / Math.max(k, 1), rr = Math.min(W * 0.36, H * 0.38) * (two && i % 2 ? 0.68 : 1);
      m.set(j, [W / 2 + Math.cos(a) * rr * (W > H ? 1.25 : 1), H / 2 + Math.sin(a) * rr]);
    });
    return m;
  };
  const snapshot = () => new Map(nodes.map((n, i) => [i, [n.dx ?? n.sx, n.dy ?? n.sy, n.da ?? 1]]));
  const bar = document.createElement('div'); bar.className = 'cl-focusbar'; wrap.appendChild(bar);
  const showBar = () => {
    bar.replaceChildren();
    if (mode !== 'focus') { bar.style.display = 'none'; return; }
    const n = nodes[fidx];
    const name = document.createElement('span'); name.className = 'nm'; name.textContent = n.label.toLowerCase();
    const info = document.createElement('span'); info.className = 'in';
    info.textContent = `${words(n.kind === 'entity' ? 'asset' : n.kind)} · ${rel.size} relationship${rel.size === 1 ? '' : 's'}`;
    const back = document.createElement('button'); back.textContent = 'back to 3d'; back.onclick = () => unfocus();
    bar.append(name, info, back); bar.style.display = 'flex';
  };
  const focus = (i, animate = true) => {
    from = animate ? snapshot() : null; t0 = performance.now();
    mode = 'focus'; fidx = i; lay = layout(i); keep.focus = nodes[i].id; hover = null; showBar(); dirty = true;
  };
  const unfocus = () => {
    if (mode !== 'focus') return;
    from = snapshot(); t0 = performance.now(); mode = '3d'; fidx = -1; keep.focus = null; showBar(); dirty = true;
    setTriggerValue('select', '-');  // '-': nothing selected any more
  };
  const moving = () => from && performance.now() - t0 < T;

  // ---- drawing (far to near, so nearer nodes cover what is behind them) ----
  const arrow = (x1, y1, x2, y2, back) => {  // a small head at (x2, y2), set back from the node's edge
    const a = Math.atan2(y2 - y1, x2 - x1), ex = x2 - Math.cos(a) * back, ey = y2 - Math.sin(a) * back;
    ctx.beginPath(); ctx.moveTo(ex, ey);
    ctx.lineTo(ex - Math.cos(a - 0.42) * 7, ey - Math.sin(a - 0.42) * 7);
    ctx.lineTo(ex - Math.cos(a + 0.42) * 7, ey - Math.sin(a + 0.42) * 7);
    ctx.closePath(); ctx.fill();
  };
  const draw = () => {
    if (!wrap.isConnected || !wrap.clientWidth) return;  // hidden tab: nothing to paint
    project();
    const e = from ? ease(Math.min(1, (performance.now() - t0) / T)) : 1, flat = mode === 'focus';
    for (const [i, n] of nodes.entries()) {  // where each node is drawn: its 3D projection, its focus place, or in between
      const tg = flat ? (lay.get(i) || [n.sx, n.sy]) : [n.sx, n.sy], ta = flat ? (lay.has(i) ? 1 : 0) : 1;
      const f0 = from ? from.get(i) : null;
      n.dx = f0 ? f0[0] + (tg[0] - f0[0]) * e : tg[0]; n.dy = f0 ? f0[1] + (tg[1] - f0[1]) * e : tg[1];
      n.da = f0 ? f0[2] + (ta - f0[2]) * e : ta;
      const rf = flat ? (i === fidx ? Math.max(9, n.r * 1.6) : Math.max(4, n.r * 1.15)) : n.rs;
      n.dr = f0 ? n.rs + (rf - n.rs) * (flat ? e : 1 - e) : rf;
      n.df = flat ? 1 - (1 - n.fade) * (1 - e) : n.fade;
    }
    if (e >= 1) from = null;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.globalAlpha = 1; ctx.fillStyle = C.bg; ctx.fillRect(0, 0, W, H);
    const fi = flat ? fidx : (hover ? idx.get(hover.id) : -1);
    const hv = hover ? idx.get(hover.id) : -1;
    ctx.setLineDash([]);
    for (const l of links) {
      const a = nodes[l.s], b = nodes[l.t], vis = Math.min(a.da, b.da);
      if (vis <= 0.01) continue;
      const touches = l.s === fi || l.t === fi, kind = l.type === 'kind_of';
      if (flat && touches) continue;  // drawn below, named
      const fade = (a.df + b.df) / 2;
      ctx.globalAlpha = vis * fade * (flat ? 0.16 : fi < 0 ? (kind ? 0.55 : 0.26) : (touches ? 0.9 : 0.04));
      ctx.strokeStyle = (kind || (fi >= 0 && touches)) ? C.accent : C.ink;
      ctx.lineWidth = (!flat && fi >= 0 && touches) ? 1.4 : (kind ? 1.1 : 0.7);
      ctx.beginPath(); ctx.moveTo(a.dx, a.dy); ctx.lineTo(b.dx, b.dy); ctx.stroke();
    }
    if (fidx >= 0) {  // the focused node's relationships: a line each, an arrow, a name
      const f = nodes[fidx];
      for (const [j, rs] of rel) {
        const o = nodes[j], on = hv < 0 || hv === j || hv === fidx;
        ctx.globalAlpha = Math.min(f.da, o.da) * (on ? 1 : 0.25);
        ctx.strokeStyle = C.accent; ctx.fillStyle = C.accent; ctx.lineWidth = on && hv === j ? 1.6 : 1.1;
        ctx.beginPath(); ctx.moveTo(f.dx, f.dy); ctx.lineTo(o.dx, o.dy); ctx.stroke();
        if (rs.some(r => r.out)) arrow(f.dx, f.dy, o.dx, o.dy, o.dr + 2);
        if (rs.some(r => !r.out)) arrow(o.dx, o.dy, f.dx, f.dy, f.dr + 2);
        const text = [...new Set(rs.map(r => r.type))].join(' · ');
        const mx = f.dx + (o.dx - f.dx) * 0.55, my = f.dy + (o.dy - f.dy) * 0.55;
        ctx.font = '10.5px "Inter Tight", Inter, "Segoe UI", sans-serif';
        const w = ctx.measureText(text).width;
        ctx.globalAlpha = Math.min(f.da, o.da) * (on ? 1 : 0.35);
        ctx.fillStyle = C.bg; ctx.fillRect(mx - w / 2 - 4, my - 8, w + 8, 15);
        ctx.fillStyle = C.accent; ctx.fillText(text, mx - w / 2, my + 3.5);
      }
    }
    const order = nodes.map((n, i) => i).sort((i, j) => flat ? (i === fidx) - (j === fidx) : nodes[j].sz - nodes[i].sz);
    for (const i of order) {
      const n = nodes[i];
      if (n.da <= 0.01) continue;
      const on = flat ? true : (fi < 0 || i === fi || nodes[fi].nb.has(i)), r = n.dr;
      ctx.globalAlpha = n.da * n.df * (on ? 1 : 0.1);
      ctx.setLineDash([]);
      ctx.beginPath(); ctx.arc(n.dx, n.dy, r, 0, 6.283);
      if (n.kind === 'category') {  // a general category: the hub its kinds hang from, a disc in a soft glow
        const g = ctx.createRadialGradient(n.dx, n.dy, r * 0.6, n.dx, n.dy, r * 2.8);
        g.addColorStop(0, C.glow); g.addColorStop(1, C.glow0);
        ctx.fillStyle = g; ctx.beginPath(); ctx.arc(n.dx, n.dy, r * 2.8, 0, 6.283); ctx.fill();
        ctx.beginPath(); ctx.arc(n.dx, n.dy, r, 0, 6.283); ctx.fillStyle = C.accent; ctx.fill();
      } else if (n.kind === 'entity') {
        ctx.fillStyle = C.accent; ctx.fill();
        if (n.shared > 1) { ctx.beginPath(); ctx.arc(n.dx, n.dy, r + 3.5, 0, 6.283); ctx.strokeStyle = C.accent; ctx.lineWidth = 1; ctx.stroke(); }
      } else if (n.kind === 'rulebook') { ctx.fillStyle = C.bg; ctx.fill(); ctx.strokeStyle = C.ink; ctx.lineWidth = 1.6; ctx.stroke(); }
      else if (n.certainty === 'inferred') { ctx.fillStyle = C.bg; ctx.fill(); ctx.setLineDash([2, 2]); ctx.strokeStyle = C.accent; ctx.lineWidth = 1.2; ctx.stroke(); }
      else if (n.certainty === 'suggested') { ctx.fillStyle = C.bg; ctx.fill(); ctx.strokeStyle = C.accent; ctx.lineWidth = 1.4; ctx.stroke(); }
      else { ctx.globalAlpha *= (n.certainty === 'stated' ? 0.7 : 1); ctx.fillStyle = C.ink; ctx.fill(); }
      if (flat || big(n) || nodes.length <= 60 || zoom * n.sf > 1.4 || (fi >= 0 && on)) {  // small graphs: every label
        const centre = flat && i === fidx, left = flat && !centre && n.dx < W / 2 - 4;
        ctx.globalAlpha = n.da * n.df * (on ? (big(n) || flat ? 1 : 0.85) : 0.1);
        ctx.fillStyle = big(n) || flat ? C.ink : C.dim;
        ctx.font = `${centre ? '500 15' : n.kind === 'category' ? '500 13' : big(n) ? '12' : flat ? '11.5' : '10.5'}px "Inter Tight", Inter, "Segoe UI", sans-serif`;
        const text = n.label.toLowerCase(), w = ctx.measureText(text).width;
        if (centre) {  // on a paper-coloured band, so the lines under it do not cross the name
          const a0 = ctx.globalAlpha, fs = ctx.fillStyle;
          ctx.fillStyle = C.bg; ctx.fillRect(n.dx - w / 2 - 5, n.dy + r + 4, w + 10, 18);
          ctx.globalAlpha = a0; ctx.fillStyle = fs; ctx.fillText(text, n.dx - w / 2, n.dy + r + 17);
        }
        else ctx.fillText(text, left ? n.dx - r - 5 - w : n.dx + r + 4, n.dy + 4);
      }
    }
  };

  const loop = () => {
    const spin = auto && mode === '3d' && !hover && !drag && !turn && !pan;
    if (spin) yaw += 0.0018;
    if (alpha > 0.02 || drag) tick();
    if (spin || alpha > 0.02 || drag || dirty || moving()) { draw(); dirty = false; }
    keep.cam = [yaw, pitch, zoom, tx, ty, auto];
    raf = requestAnimationFrame(loop);
  };

  // ---- interaction: drag background to turn, shift- or right-drag to pan, drag a node to move it; click to focus ----
  const at = (ev) => { const r = canvas.getBoundingClientRect(); return [ev.clientX - r.left, ev.clientY - r.top]; };
  const pick = (ev) => {
    const [mx, my] = at(ev);
    let best = null;
    for (const n of nodes) {
      if (n.dx === undefined || (n.da ?? 1) < 0.5) continue;
      if (Math.hypot(n.dx - mx, n.dy - my) < (n.dr ?? n.rs) + 5 && (!best || mode === 'focus' || n.sz < best.sz)) best = n;
    }
    return best;
  };
  let turn = null, pan = null, moved = false;
  canvas.oncontextmenu = (ev) => ev.preventDefault();
  canvas.onmousedown = (ev) => {
    moved = false;
    if (mode === 'focus') return;  // the flat map stays put; a click refocuses or goes back
    const n = ev.button === 0 && !ev.shiftKey ? pick(ev) : null;
    if (n) { drag = n; dragZ = n.sz; alpha = Math.max(alpha, 0.3); }
    else if (ev.button === 2 || ev.shiftKey) pan = [ev.clientX - tx, ev.clientY - ty];
    else turn = [ev.clientX, ev.clientY, yaw, pitch];
    canvas.style.cursor = 'grabbing';
  };
  canvas.onmousemove = (ev) => {
    if (drag) { const [mx, my] = at(ev); [drag.x, drag.y, drag.z] = unproject(mx, my, dragZ); moved = true; dirty = true; return; }
    if (turn) {
      const dx = ev.clientX - turn[0], dy = ev.clientY - turn[1];
      if (Math.abs(dx) + Math.abs(dy) > 2) { moved = true; auto = false; }  // you took the wheel: stop turning by itself
      yaw = turn[2] + dx * 0.008; pitch = Math.max(-1.45, Math.min(1.45, turn[3] - dy * 0.008)); dirty = true; return;
    }
    if (pan) { tx = ev.clientX - pan[0]; ty = ev.clientY - pan[1]; moved = true; dirty = true; return; }
    const n = pick(ev);
    if (n !== hover) { hover = n; canvas.style.cursor = n ? 'pointer' : (mode === 'focus' ? 'default' : 'grab'); dirty = true; }
  };
  canvas.onmouseup = (ev) => {
    if (!moved) {
      const n = pick(ev);
      if (n) { const i = idx.get(n.id); if (i !== fidx) focus(i); setTriggerValue('select', n.id); }
      else if (mode === 'focus') unfocus();
    }
    drag = null; turn = null; pan = null; canvas.style.cursor = hover ? 'pointer' : (mode === 'focus' ? 'default' : 'grab');
  };
  canvas.onmouseleave = () => { drag = null; turn = null; pan = null; if (hover) { hover = null; dirty = true; } };
  canvas.onwheel = (ev) => {
    if (mode === 'focus') return;
    ev.preventDefault();
    const [mx, my] = at(ev), f = Math.exp(-ev.deltaY * 0.0015), nk = Math.min(8, Math.max(0.2, zoom * f));
    tx = mx - W / 2 - (mx - W / 2 - tx) * nk / zoom; ty = my - H / 2 - (my - H / 2 - ty) * nk / zoom; zoom = nk; dirty = true;
  };
  canvas.ondblclick = () => { if (mode === 'focus') { unfocus(); return; } yaw = YAW; pitch = PITCH; fit(); auto = !still; dirty = true; };
  const onkey = (ev) => { if (ev.key === 'Escape' && mode === 'focus' && wrap.isConnected) unfocus(); };
  window.addEventListener('keydown', onkey);

  // back where it was before the rerun: same camera, same focus, no animation
  if (keep.cam) [yaw, pitch, zoom, tx, ty, auto] = keep.cam;
  if (keep.focus && idx.has(keep.focus)) focus(idx.get(keep.focus), false); else showBar();
  draw(); raf = requestAnimationFrame(loop);
  const ro = new ResizeObserver(() => { resize(); if (mode === 'focus') lay = layout(fidx); dirty = true; });
  ro.observe(wrap);
  canvas.__clNodes = () => { project(); draw(); return nodes.map(n => ({ id: n.id, kind: n.kind, x: n.dx ?? n.sx, y: n.dy ?? n.sy, shown: (n.da ?? 1) > 0.5 })); };
  canvas.__clFocus = () => (mode === 'focus' ? nodes[fidx].id : null);
  parentElement.__clStop = () => { cancelAnimationFrame(raf); ro.disconnect(); window.removeEventListener('keydown', onkey); };
  return parentElement.__clStop;
}
"""

_force_graph = st.components.v2.component("clarum_force_graph", css=_GRAPH_CSS, js=_GRAPH_JS)


def force_graph(graph: dict, height: int = 560, key: str = "graph"):
    colors = {"bg": BG, "ink": INK, "accent": ACCENT, "dim": "#6F6E69", "glow": "rgba(34,31,195,.28)", "glow0": "rgba(34,31,195,0)"}
    return _force_graph(data={**graph, "colors": colors, "height": height}, key=key, on_select_change=lambda: None)


# ---- autoscroll: keep the transcript pinned to the latest line -----------------------------

_AUTOSCROLL_JS = """
export default function(component) {
  const { data } = component;
  const go = () => {
    const host = document.querySelector('.st-key-' + data.key);
    if (!host) return;
    for (const el of [host, ...host.querySelectorAll('div')]) {
      const oy = getComputedStyle(el).overflowY;
      if ((oy === 'auto' || oy === 'scroll') && el.scrollHeight > el.clientHeight + 4) el.scrollTop = el.scrollHeight;
    }
  };
  setTimeout(go, 60); setTimeout(go, 400);
}
"""

_autoscroll = st.components.v2.component("clarum_autoscroll", js=_AUTOSCROLL_JS)


def autoscroll(container_key: str, length: int) -> None:
    _autoscroll(data={"key": container_key, "n": length}, key=f"autoscroll_{container_key}")


# ---- rotating poem lines: erase, then type the next one, every 10 seconds -----------------------

_QUOTE_CSS = f"""
.cl-q {{ font-family: {SANS}; text-transform: lowercase; color: {ACCENT}; font-weight: 500; letter-spacing: -.025em;
  min-height: 1.45em; margin: .35rem 0 0 0; font-size: 1.12rem; line-height: 1.3; }}
.cl-q .a {{ font-weight: 400; font-size: .7rem; letter-spacing: .01em; text-transform: uppercase; margin-left: .6rem; color: #8A8984;
  transition: opacity .4s; white-space: nowrap; }}
.cl-q .c {{ display: inline-block; width: 1px; height: 1em; margin-left: 2px; vertical-align: -.12em; background: #A3A1E8;
  animation: clblink 1s steps(1) infinite; }}
@keyframes clblink {{ 50% {{ opacity: 0; }} }}
"""

_QUOTE_JS = """
export default function(component) {
  const { data, parentElement } = component;
  if (parentElement.__clq) return parentElement.__clq;          // already running: survive reruns without restarting
  const root = document.createElement('div'); root.className = 'cl-q';
  const t = document.createElement('span'); t.className = 't';
  const c = document.createElement('span'); c.className = 'c';
  const a = document.createElement('span'); a.className = 'a';
  root.append(t, c, a); parentElement.appendChild(root);

  const quotes = data.quotes.slice();
  for (let i = quotes.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [quotes[i], quotes[j]] = [quotes[j], quotes[i]]; }
  const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  let idx = 0, timers = [];
  const later = (fn, ms) => timers.push(setTimeout(fn, ms));
  const type = (text, i, done) => { if (i > text.length) return done(); t.textContent = text.slice(0, i); later(() => type(text, i + 1, done), 38); };
  const erase = (done) => { const s = t.textContent; if (!s.length) return done(); t.textContent = s.slice(0, -1); later(() => erase(done), 14); };
  const show = () => {
    const [text, attr] = quotes[idx % quotes.length]; idx++;
    if (reduce) { t.textContent = text; a.textContent = attr; a.style.opacity = 1; later(show, data.every); return; }
    a.style.opacity = 0;
    erase(() => type(text, 0, () => { a.textContent = attr; a.style.opacity = 1; later(() => { a.style.opacity = 0; later(show, 400); }, data.every); }));
  };
  show();
  parentElement.__clq = () => { timers.forEach(clearTimeout); parentElement.__clq = null; };
  return parentElement.__clq;
}
"""

_rotating_quote = st.components.v2.component("clarum_quote", css=_QUOTE_CSS, js=_QUOTE_JS)


def rotating_quote(quotes: list[tuple[str, str]], every_ms: int = 10000) -> None:
    _rotating_quote(data={"quotes": [list(q) for q in quotes], "every": every_ms}, key="quote")
