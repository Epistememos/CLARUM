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
