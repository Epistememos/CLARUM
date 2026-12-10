"""Two small interactive components (Streamlit components v2, inline JS, no external libraries).

* session_list: Claude-style list of workflows. Click opens; right-click opens a menu
  (re-check / skip phase / export).
* force_graph: Obsidian-style force-directed graph (drag, zoom, hover highlights neighbours,
  click selects a node).

All text coming from sessions or the model is inserted with textContent / canvas fillText,
never as HTML.
"""
from __future__ import annotations

import streamlit as st

from . import art

INK = art.INK
BG = art.BG
ACCENT = art.ROSE
PANEL = "#1F160D"

# ---- session list ---------------------------------------------------------------------------

_LIST_CSS = f"""
.cl-sessions {{ position: relative; font-family: "Anthropic Sans", "Inter", "Segoe UI", sans-serif; color: {INK};
  text-transform: lowercase; user-select: none; }}
.cl-new {{ width: 100%; display: flex; align-items: center; gap: 10px; text-align: left; background: transparent; color: {INK};
  border: none; border-radius: 8px; padding: 7px 8px; font: inherit; font-size: 14px; cursor: pointer; margin-bottom: 10px; }}
.cl-new:hover {{ background: {PANEL}; }}
.cl-new .ic {{ width: 22px; height: 22px; border-radius: 50%; background: {ACCENT}; color: {BG}; display: inline-flex;
  align-items: center; justify-content: center; font-size: 16px; line-height: 1; }}
.cl-group {{ font-size: 12px; opacity: .6; margin: 12px 0 4px 10px; letter-spacing: .04em; }}
.cl-item {{ padding: 7px 10px; border-radius: 8px; cursor: pointer; white-space: nowrap; overflow: hidden;
  text-overflow: ellipsis; font-size: 14px; }}
.cl-item:hover {{ background: {PANEL}; }}
.cl-item.sel {{ background: #2A1F14; }}
.cl-item .ph {{ font-size: 11px; opacity: .55; margin-left: 6px; }}
.cl-menu {{ position: absolute; z-index: 10; min-width: 150px; background: #2A1F14; border: none;
  border-radius: 8px; padding: 4px; box-shadow: 0 6px 24px rgba(15,7,0,.6); }}
.cl-menu div {{ padding: 7px 12px; border-radius: 6px; cursor: pointer; font-size: 13px; }}
.cl-menu div:hover {{ background: rgba(232,161,172,.18); }}
.cl-menu div.off {{ opacity: .35; cursor: default; }}
.cl-menu div.off:hover {{ background: transparent; }}
.cl-empty {{ font-size: 13px; opacity: .5; margin: 6px 10px; font-style: italic; }}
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
.cl-graph {{ width: 100%; border-radius: 10px; overflow: hidden; background: {BG}; }}
.cl-graph canvas {{ display: block; cursor: grab; }}
"""

_GRAPH_JS = """
export default function(component) {
  const { data, setTriggerValue, parentElement } = component;
  if (parentElement.__clStop) parentElement.__clStop();
  const prev = parentElement.querySelector('.cl-graph');
  if (prev) prev.remove();

  const C = data.colors, H = data.height || 560, dpr = window.devicePixelRatio || 1;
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

  const nodes = data.nodes.map(n => ({ ...n }));
  const idx = new Map(nodes.map((n, i) => [n.id, i]));
  const links = data.links.filter(l => idx.has(l.source) && idx.has(l.target) && l.source !== l.target)
                          .map(l => ({ ...l, s: idx.get(l.source), t: idx.get(l.target) }));
  nodes.forEach(n => { n.deg = 0; n.nb = new Set(); });
  links.forEach(l => { nodes[l.s].deg++; nodes[l.t].deg++; nodes[l.s].nb.add(l.t); nodes[l.t].nb.add(l.s); });
  const hash = (s) => { let x = 2166136261; for (const c of s) { x ^= c.charCodeAt(0); x = Math.imul(x, 16777619); } return (x >>> 0) / 4294967295; };
  nodes.forEach(n => {
    const a = hash(n.id) * 6.283, r = 40 + hash(n.id + '~') * 220;
    n.x = Math.cos(a) * r; n.y = Math.sin(a) * r; n.vx = 0; n.vy = 0;
    n.r = n.kind === 'entity' ? 6 + Math.min(10, n.deg * 0.7) : n.kind === 'rulebook' ? 7 : 2.5 + Math.min(4, Math.sqrt(n.deg) * 1.1);
  });

  let alpha = 1, drag = null, hover = null, k = 1, tx = 0, ty = 0, raf = 0;
  const tick = () => {
    const N = nodes.length;
    for (let i = 0; i < N; i++) {
      const a = nodes[i];
      for (let j = i + 1; j < N; j++) {
        const b = nodes[j];
        let dx = a.x - b.x, dy = a.y - b.y, d2 = dx * dx + dy * dy + 0.01;
        if (d2 > 360000) continue;
        const d = Math.sqrt(d2), f = ((a.kind === 'entity' || b.kind === 'entity') ? 2600 : 1300) / d2 * alpha;
        dx /= d; dy /= d; a.vx += dx * f; a.vy += dy * f; b.vx -= dx * f; b.vy -= dy * f;
      }
    }
    for (const l of links) {
      const a = nodes[l.s], b = nodes[l.t];
      const dx = b.x - a.x, dy = b.y - a.y, d = Math.sqrt(dx * dx + dy * dy) || 1;
      const rest = (a.kind === 'entity' || b.kind === 'entity') ? 95 : 55, f = 0.05 * alpha * (d - rest) / d;
      a.vx += dx * f; a.vy += dy * f; b.vx -= dx * f; b.vy -= dy * f;
    }
    for (const n of nodes) {
      n.vx -= n.x * 0.003 * alpha; n.vy -= n.y * 0.003 * alpha;
      if (n === drag) { n.vx = 0; n.vy = 0; continue; }
      n.vx *= 0.55; n.vy *= 0.55; n.x += n.vx; n.y += n.vy;
    }
    alpha *= 0.985;
  };
  for (let i = 0; i < 320; i++) tick();

  const fit = () => {
    if (!nodes.length) return;
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const n of nodes) { x0 = Math.min(x0, n.x); y0 = Math.min(y0, n.y); x1 = Math.max(x1, n.x); y1 = Math.max(y1, n.y); }
    k = Math.min(1.6, 0.9 * Math.min(W / (x1 - x0 + 160), H / (y1 - y0 + 60)));
    tx = W / 2 - k * (x0 + x1) / 2; ty = H / 2 - k * (y0 + y1) / 2;
  };
  fit();

  const draw = () => {
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.globalAlpha = 1; ctx.fillStyle = C.bg; ctx.fillRect(0, 0, W, H);
    ctx.setTransform(dpr * k, 0, 0, dpr * k, dpr * tx, dpr * ty);
    const fi = hover ? idx.get(hover.id) : -1;
    for (const l of links) {
      const on = fi < 0 || l.s === fi || l.t === fi;
      ctx.globalAlpha = fi < 0 ? 0.28 : (on ? 0.85 : 0.05);
      ctx.strokeStyle = (fi >= 0 && on) ? C.accent : C.ink;
      ctx.lineWidth = (on && fi >= 0 ? 1.3 : 0.7) / k;
      ctx.beginPath(); ctx.moveTo(nodes[l.s].x, nodes[l.s].y); ctx.lineTo(nodes[l.t].x, nodes[l.t].y); ctx.stroke();
    }
    nodes.forEach((n, i) => {
      const on = fi < 0 || i === fi || nodes[fi].nb.has(i);
      ctx.globalAlpha = on ? 1 : 0.12;
      ctx.setLineDash([]);
      ctx.beginPath(); ctx.arc(n.x, n.y, n.r, 0, 6.283);
      if (n.kind === 'entity') { ctx.fillStyle = C.accent; ctx.fill(); }
      else if (n.kind === 'rulebook') { ctx.fillStyle = C.bg; ctx.fill(); ctx.strokeStyle = C.ink; ctx.lineWidth = 1.6 / k; ctx.stroke(); }
      else if (n.certainty === 'inferred') { ctx.fillStyle = C.bg; ctx.fill(); ctx.setLineDash([2 / k, 2 / k]); ctx.strokeStyle = C.accent; ctx.lineWidth = 1.2 / k; ctx.stroke(); }
      else if (n.certainty === 'suggested') { ctx.fillStyle = C.bg; ctx.fill(); ctx.strokeStyle = C.accent; ctx.lineWidth = 1.4 / k; ctx.stroke(); }
      else { ctx.globalAlpha *= (n.certainty === 'stated' ? 0.7 : 1); ctx.fillStyle = C.ink; ctx.fill(); }
      if (n.kind === 'entity' && n.shared > 1) {
        ctx.setLineDash([]); ctx.beginPath(); ctx.arc(n.x, n.y, n.r + 3.5, 0, 6.283);
        ctx.strokeStyle = C.accent; ctx.lineWidth = 1 / k; ctx.stroke();
      }
      const big = n.kind === 'entity' || n.kind === 'rulebook';
      if (big || k > 1.25 || (fi >= 0 && on)) {
        ctx.globalAlpha = on ? (big ? 1 : 0.85) : 0.1;
        ctx.fillStyle = big ? C.ink : C.dim;
        ctx.font = `${(big ? 12 : 10.5) / k}px Inter, "Segoe UI", sans-serif`;
        ctx.fillText(n.label.toLowerCase(), n.x + n.r + 4 / k, n.y + 3.5 / k);
      }
    });
  };

  const loop = () => { if (alpha > 0.02 || drag) { tick(); draw(); } raf = requestAnimationFrame(loop); };
  draw(); raf = requestAnimationFrame(loop);

  const world = (ev) => { const r = canvas.getBoundingClientRect(); return [(ev.clientX - r.left - tx) / k, (ev.clientY - r.top - ty) / k]; };
  const pick = (ev) => {
    const [x, y] = world(ev);
    let best = null, bd = Infinity;
    for (const n of nodes) { const d = Math.hypot(n.x - x, n.y - y); if (d < n.r + 5 / k && d < bd) { best = n; bd = d; } }
    return best;
  };
  let pan = null, moved = false;
  canvas.onmousedown = (ev) => {
    moved = false; const n = pick(ev);
    if (n) { drag = n; alpha = Math.max(alpha, 0.3); } else { pan = [ev.clientX - tx, ev.clientY - ty]; }
    canvas.style.cursor = 'grabbing';
  };
  canvas.onmousemove = (ev) => {
    if (drag) { const [x, y] = world(ev); drag.x = x; drag.y = y; moved = true; draw(); return; }
    if (pan) { tx = ev.clientX - pan[0]; ty = ev.clientY - pan[1]; moved = true; draw(); return; }
    const n = pick(ev);
    if (n !== hover) { hover = n; canvas.style.cursor = n ? 'pointer' : 'grab'; draw(); }
  };
  canvas.onmouseup = (ev) => {
    if (!moved) { const n = pick(ev); if (n) setTriggerValue('select', n.id); }
    drag = null; pan = null; canvas.style.cursor = hover ? 'pointer' : 'grab';
  };
  canvas.onmouseleave = () => { drag = null; pan = null; if (hover) { hover = null; draw(); } };
  canvas.onwheel = (ev) => {
    ev.preventDefault();
    const r = canvas.getBoundingClientRect(), mx = ev.clientX - r.left, my = ev.clientY - r.top;
    const f = Math.exp(-ev.deltaY * 0.0015), nk = Math.min(6, Math.max(0.2, k * f));
    tx = mx - (mx - tx) * nk / k; ty = my - (my - ty) * nk / k; k = nk; draw();
  };
  canvas.ondblclick = () => { fit(); draw(); };
  const ro = new ResizeObserver(() => { resize(); draw(); });
  ro.observe(wrap);
  canvas.__clNodes = () => nodes.map(n => ({ id: n.id, kind: n.kind, x: n.x * k + tx, y: n.y * k + ty }));
  parentElement.__clStop = () => { cancelAnimationFrame(raf); ro.disconnect(); };
  return parentElement.__clStop;
}
"""

_force_graph = st.components.v2.component("clarum_force_graph", css=_GRAPH_CSS, js=_GRAPH_JS)


def force_graph(graph: dict, height: int = 560, key: str = "graph"):
    colors = {"bg": BG, "ink": INK, "accent": ACCENT, "dim": "#BDB4A6"}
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
.cl-q {{ font-family: "Anthropic Serif", "Source Serif 4", Georgia, serif; text-transform: lowercase; color: {INK};
  min-height: 1.7em; margin: .1rem 0 0 0; font-size: 1.05rem; line-height: 1.6; }}
.cl-q .t {{ font-style: italic; }}
.cl-q .a {{ font-style: normal; font-size: .8rem; letter-spacing: .04em; margin-left: .6rem; color: {ACCENT};
  transition: opacity .4s; }}
.cl-q .c {{ display: inline-block; width: 1px; height: 1.05em; margin-left: 2px; vertical-align: -.15em; background: {INK};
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
