"""Two small interactive components (Streamlit components v2, inline JS, no external libraries).

* session_list: Claude-style list of workflows. Click opens; right-click opens a menu
  (re-check / skip phase / export).
* force_graph: Obsidian-style 3D force-directed graph (drag to turn, drag a node to move it,
  scroll to zoom, hover highlights neighbours, click selects a node). Drawn on a canvas with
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
PANEL = "#EDEDE9"
SANS = '"Inter Tight", "Inter", "Segoe UI", sans-serif'

# ---- session list ---------------------------------------------------------------------------

_LIST_CSS = f"""
.cl-sessions {{ position: relative; font-family: {SANS}; color: {INK}; letter-spacing: -.005em;
  text-transform: lowercase; user-select: none; }}
.cl-new {{ width: 100%; display: flex; align-items: center; gap: 8px; text-align: left; background: transparent; color: {INK};
  border: none; border-radius: 3px; padding: 5px 6px; font: inherit; font-size: 13px; font-weight: 500; cursor: pointer; margin-bottom: 4px; }}
.cl-new:hover {{ background: {PANEL}; }}
.cl-new .ic {{ width: 18px; height: 18px; border-radius: 50%; background: #000; color: #fff; display: inline-flex;
  align-items: center; justify-content: center; font-size: 13px; line-height: 1; }}
.cl-new:hover .ic {{ background: {ACCENT}; }}
.cl-group {{ font-size: 10.5px; font-weight: 500; color: #8A8984; margin: 9px 0 2px 6px; text-transform: uppercase; letter-spacing: .01em; }}
.cl-item {{ padding: 4px 6px; border-radius: 3px; cursor: pointer; white-space: nowrap; overflow: hidden;
  text-overflow: ellipsis; font-size: 13px; line-height: 1.35; }}
.cl-item:hover {{ background: {PANEL}; }}
.cl-item.sel {{ background: #fff; box-shadow: inset 2px 0 0 {ACCENT}; }}
.cl-item .ph {{ font-size: 10.5px; color: #8A8984; margin-left: 6px; }}
.cl-menu {{ position: absolute; z-index: 10; min-width: 150px; background: #0B0B0A; color: #F7F7F7; border: none;
  border-radius: 3px; padding: 3px; box-shadow: 0 6px 20px rgba(0,0,0,.18); }}
.cl-menu div {{ padding: 5px 10px; border-radius: 2px; cursor: pointer; font-size: 12.5px; }}
.cl-menu div:hover {{ background: {ACCENT}; }}
.cl-menu div.off {{ opacity: .35; cursor: default; }}
.cl-menu div.off:hover {{ background: transparent; }}
.cl-empty {{ font-size: 12.5px; color: #8A8984; margin: 4px 6px; }}
"""

_LIST_JS = """
export default function(component) {
  const { data, setTriggerValue, parentElement } = component;
  const old = parentElement.querySelector('.cl-sessions');
  if (old) old.remove();
  const root = document.createElement('div');
  root.className = 'cl-sessions';
  parentElement.appendChild(root);

  const nb = document.createElement('button');
  nb.className = 'cl-new';
  const ic = document.createElement('span'); ic.className = 'ic'; ic.textContent = '+';
  nb.appendChild(ic); nb.appendChild(document.createTextNode('new workflow'));
  nb.onclick = () => setTriggerValue('new', Date.now());
  root.appendChild(nb);

  let menu = null;
  const close = () => { if (menu) { menu.remove(); menu = null; } };
  const groups = data.groups || [];
  if (!groups.length) {
    const e = document.createElement('div'); e.className = 'cl-empty'; e.textContent = 'no workflows yet'; root.appendChild(e);
  }
  for (const g of groups) {
    const h = document.createElement('div'); h.className = 'cl-group'; h.textContent = g.label; root.appendChild(h);
    for (const it of g.items) {
      const d = document.createElement('div');
      d.className = 'cl-item' + (it.id === data.current ? ' sel' : '');
      d.title = it.title;
      d.textContent = it.title;
      const ph = document.createElement('span'); ph.className = 'ph'; ph.textContent = it.phase; d.appendChild(ph);
      d.onclick = () => { close(); setTriggerValue('open', it.id); };
      d.oncontextmenu = (ev) => {
        ev.preventDefault(); close();
        const r = root.getBoundingClientRect();
        menu = document.createElement('div'); menu.className = 'cl-menu';
        menu.style.left = Math.min(ev.clientX - r.left, r.width - 150) + 'px';
        menu.style.top = (ev.clientY - r.top) + 'px';
        for (const [label, action, off] of [['re-check', 'recheck', false], ['skip phase', 'skip', it.complete], ['export', 'export', false]]) {
          const m = document.createElement('div');
          m.textContent = label;
          if (off) { m.className = 'off'; }
          else { m.onclick = (e2) => { e2.stopPropagation(); close(); setTriggerValue('action', { id: it.id, action, t: Date.now() }); }; }
          menu.appendChild(m);
        }
        root.appendChild(menu);
        setTimeout(() => window.addEventListener('click', close, { once: true }), 0);
      };
      root.appendChild(d);
    }
  }
  window.addEventListener('keydown', (e) => { if (e.key === 'Escape') close(); });
}
"""

_session_list = st.components.v2.component("clarum_session_list", css=_LIST_CSS, js=_LIST_JS)


def session_list(groups: list[dict], current: str | None, key: str = "sessions"):
    return _session_list(data={"groups": groups, "current": current}, key=key,
                         on_open_change=lambda: None, on_action_change=lambda: None, on_new_change=lambda: None)


# ---- force graph ----------------------------------------------------------------------------

_GRAPH_CSS = f"""
.cl-graph {{ width: 100%; border: 1px solid #E4E3DE; overflow: hidden; background: {BG}; }}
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

  // ---- drawing (far to near, so nearer nodes cover what is behind them) ----
  const draw = () => {
    if (!wrap.isConnected || !wrap.clientWidth) return;  // hidden tab: nothing to paint
    project();
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.globalAlpha = 1; ctx.fillStyle = C.bg; ctx.fillRect(0, 0, W, H);
    const fi = hover ? idx.get(hover.id) : -1;
    ctx.setLineDash([]);
    for (const l of links) {
      const a = nodes[l.s], b = nodes[l.t], on = fi < 0 || l.s === fi || l.t === fi, fade = (a.fade + b.fade) / 2;
      const kind = l.type === 'kind_of';
      ctx.globalAlpha = fade * (fi < 0 ? (kind ? 0.55 : 0.26) : (on ? 0.9 : 0.04));
      ctx.strokeStyle = (kind || (fi >= 0 && on)) ? C.accent : C.ink;
      ctx.lineWidth = (fi >= 0 && on) ? 1.4 : (kind ? 1.1 : 0.7);
      ctx.beginPath(); ctx.moveTo(a.sx, a.sy); ctx.lineTo(b.sx, b.sy); ctx.stroke();
    }
    const order = nodes.map((n, i) => i).sort((i, j) => nodes[j].sz - nodes[i].sz);
    for (const i of order) {
      const n = nodes[i], on = fi < 0 || i === fi || nodes[fi].nb.has(i), r = n.rs;
      ctx.globalAlpha = n.fade * (on ? 1 : 0.1);
      ctx.setLineDash([]);
      ctx.beginPath(); ctx.arc(n.sx, n.sy, r, 0, 6.283);
      if (n.kind === 'category') {  // a general category: the hub its kinds hang from, a rose disc in a soft glow
        const g = ctx.createRadialGradient(n.sx, n.sy, r * 0.6, n.sx, n.sy, r * 2.8);
        g.addColorStop(0, C.glow); g.addColorStop(1, C.glow0);
        ctx.fillStyle = g; ctx.beginPath(); ctx.arc(n.sx, n.sy, r * 2.8, 0, 6.283); ctx.fill();
        ctx.beginPath(); ctx.arc(n.sx, n.sy, r, 0, 6.283); ctx.fillStyle = C.accent; ctx.fill();
      } else if (n.kind === 'entity') {
        ctx.fillStyle = C.accent; ctx.fill();
        if (n.shared > 1) { ctx.beginPath(); ctx.arc(n.sx, n.sy, r + 3.5, 0, 6.283); ctx.strokeStyle = C.accent; ctx.lineWidth = 1; ctx.stroke(); }
      } else if (n.kind === 'rulebook') { ctx.fillStyle = C.bg; ctx.fill(); ctx.strokeStyle = C.ink; ctx.lineWidth = 1.6; ctx.stroke(); }
      else if (n.certainty === 'inferred') { ctx.fillStyle = C.bg; ctx.fill(); ctx.setLineDash([2, 2]); ctx.strokeStyle = C.accent; ctx.lineWidth = 1.2; ctx.stroke(); }
      else if (n.certainty === 'suggested') { ctx.fillStyle = C.bg; ctx.fill(); ctx.strokeStyle = C.accent; ctx.lineWidth = 1.4; ctx.stroke(); }
      else { ctx.globalAlpha *= (n.certainty === 'stated' ? 0.7 : 1); ctx.fillStyle = C.ink; ctx.fill(); }
      if (big(n) || nodes.length <= 60 || zoom * n.sf > 1.4 || (fi >= 0 && on)) {  // small graphs: every label
        ctx.globalAlpha = n.fade * (on ? (big(n) ? 1 : 0.85) : 0.1);
        ctx.fillStyle = big(n) ? C.ink : C.dim;
        ctx.font = `${n.kind === 'category' ? '500 13' : big(n) ? '12' : '10.5'}px "Inter Tight", Inter, "Segoe UI", sans-serif`;
        ctx.fillText(n.label.toLowerCase(), n.sx + r + 4, n.sy + 4);
      }
    }
  };

  const loop = () => {
    const spin = auto && !hover && !drag && !turn && !pan;
    if (spin) yaw += 0.0018;
    if (alpha > 0.02 || drag) tick();
    if (spin || alpha > 0.02 || drag || dirty) { draw(); dirty = false; }
    raf = requestAnimationFrame(loop);
  };

  // ---- interaction: drag background to turn, shift- or right-drag to pan, drag a node to move it ----
  const at = (ev) => { const r = canvas.getBoundingClientRect(); return [ev.clientX - r.left, ev.clientY - r.top]; };
  const pick = (ev) => {
    const [mx, my] = at(ev);
    let best = null;
    for (const n of nodes) {
      if (n.sx === undefined) continue;
      if (Math.hypot(n.sx - mx, n.sy - my) < n.rs + 5 && (!best || n.sz < best.sz)) best = n;  // the nearest one wins
    }
    return best;
  };
  let turn = null, pan = null, moved = false;
  canvas.oncontextmenu = (ev) => ev.preventDefault();
  canvas.onmousedown = (ev) => {
    moved = false;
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
    if (n !== hover) { hover = n; canvas.style.cursor = n ? 'pointer' : 'grab'; dirty = true; }
  };
  canvas.onmouseup = (ev) => {
    if (!moved) { const n = pick(ev); if (n) setTriggerValue('select', n.id); }
    drag = null; turn = null; pan = null; canvas.style.cursor = hover ? 'pointer' : 'grab';
  };
  canvas.onmouseleave = () => { drag = null; turn = null; pan = null; if (hover) { hover = null; dirty = true; } };
  canvas.onwheel = (ev) => {
    ev.preventDefault();
    const [mx, my] = at(ev), f = Math.exp(-ev.deltaY * 0.0015), nk = Math.min(8, Math.max(0.2, zoom * f));
    tx = mx - W / 2 - (mx - W / 2 - tx) * nk / zoom; ty = my - H / 2 - (my - H / 2 - ty) * nk / zoom; zoom = nk; dirty = true;
  };
  canvas.ondblclick = () => { yaw = YAW; pitch = PITCH; fit(); auto = !still; dirty = true; };

  draw(); raf = requestAnimationFrame(loop);
  const ro = new ResizeObserver(() => { resize(); dirty = true; });
  ro.observe(wrap);
  canvas.__clNodes = () => { project(); return nodes.map(n => ({ id: n.id, kind: n.kind, x: n.sx, y: n.sy })); };
  parentElement.__clStop = () => { cancelAnimationFrame(raf); ro.disconnect(); };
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
