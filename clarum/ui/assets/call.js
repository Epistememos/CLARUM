// The board of a live call. The same card stays the same element between updates, so when one leaves it fades out, and
// the others slide to their new place instead of being redrawn. All text is inserted with textContent.
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const LEVEL = { urgent: 'urgent', must: 'must know', should: 'important', nice: 'good to know' };
const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

function build(root) {
  const bar = el('div', 'lc-bar'), key = el('div', 'lc-key'), grid = el('div', 'lc-grid'), closed = el('div', 'lc-closed'), talk = el('div', 'lc-talk');
  for (const [k, name] of Object.entries(LEVEL)) {
    const s = el('span'); s.append(el('i', k), name); key.appendChild(s);
  }
  const think = el('span', 'think'); key.appendChild(think);
  for (let i = 0; i < 3; i++) grid.appendChild(el('div', 'lc-col'));
  root.append(bar, key, grid, closed, talk);
  return { bar, key, think, grid, closed, talk, cards: new Map(), lines: '', shut: '', places: '', gone: new Set() };
}

export default function (component) {
  const { data, setTriggerValue, parentElement } = component;
  let root = parentElement.querySelector('.lc');
  if (!root) { root = el('div', 'lc'); parentElement.appendChild(root); root.ui = build(root); }
  const ui = root.ui;
  ui.send = (name, id) => setTriggerValue(name, id);

  // bar: clock, one level per voice, what is going on
  const rec = el('span', 'rec' + (data.recording ? '' : ' off'));
  ui.bar.replaceChildren(rec, el('span', 'time', data.time));
  for (const [who, level] of data.levels) {
    const lv = el('span', 'lv', who), box = el('span'), b = el('b');
    b.style.width = Math.min(100, Math.sqrt(level) * 260) + '%'; box.appendChild(b); lv.appendChild(box); ui.bar.appendChild(lv);
  }
  ui.bar.appendChild(el('span', 'note', data.status));
  ui.think.textContent = [data.thinking ? 'reading the last answers...' : '', data.waiting ? data.waiting + ' more waiting' : ''].filter(Boolean).join(' · ');

  // cards: remember where each one is, put them where they belong, then slide them there
  const before = spots(ui);
  const open = new Set(data.columns.flat().map((c) => c.id));
  for (const id of ui.gone) if (!open.has(id)) ui.gone.delete(id);
  for (const [id, c] of ui.cards) if (!open.has(id)) leave(ui, id, before);
  data.columns.forEach((cards, i) => {
    const column = ui.grid.children[i];
    cards.filter((q) => !ui.gone.has(q.id)).forEach((q, row) => {
      let c = ui.cards.get(q.id);
      if (!c) {
        c = el('button');
        c.type = 'button'; c.dataset.id = q.id; c.title = 'click when it is answered or not needed';
        c.append(el('span', 'q', q.text), el('span', 'w'), el('span', 'x', '×'));
        c.onclick = () => { const from = spots(ui); ui.gone.add(q.id); leave(ui, q.id, from); slide(ui, from); ui.send('close', q.id); };
        ui.cards.set(q.id, c);
      }
      const look = 'lc-card ' + q.importance;  // the level can change while the card is up
      if (c.className !== look) { c.className = look; c.children[1].replaceChildren(el('b', '', LEVEL[q.importance]), q.why); }
      if (column.children[row] !== c) column.insertBefore(c, column.children[row] || null);
    });
  });
  slide(ui, before);
  let none = ui.grid.nextSibling.classList.contains('lc-none') ? ui.grid.nextSibling : null;
  if (!open.size && !none) ui.grid.after(el('div', 'lc-none', data.empty)); else if (open.size && none) none.remove();
  else if (none) none.textContent = data.empty;

  const shut = JSON.stringify(data.closed);
  if (shut !== ui.shut) {
    ui.shut = shut;
    ui.closed.hidden = !data.closed.length;
    ui.closed.replaceChildren(...data.closed.map((q) => {
      const row = el('div', 'row'), t = el('span', 't', q.text), undo = el('button', 'lc-undo', 'bring back');
      if (q.answer) t.appendChild(el('q', '', q.answer));
      undo.type = 'button'; undo.onclick = () => { undo.disabled = true; ui.send('reopen', q.id); };
      row.append(el('span', 'how ' + q.how, q.how), t, undo);
      return row;
    }));
  }

  const lines = JSON.stringify(data.lines);
  if (lines !== ui.lines) {
    ui.lines = lines;
    const atEnd = ui.talk.scrollHeight - ui.talk.scrollTop - ui.talk.clientHeight < 50;
    ui.talk.replaceChildren(...(data.lines.length ? data.lines.map(([at, who, text]) => {
      if (who === 'part') return el('div', 'part', text);
      const row = el('div', who === 'you' ? 'you' : who === 'room' ? 'room' : 'expert');
      row.append(el('span', 'at', at), el('span', 'who', who === 'room' ? '' : who), el('span', 's', text));
      return row;
    }) : [el('span', 'who', 'what is said appears here, a few seconds after each pause.')]));
    if (atEnd) ui.talk.scrollTop = ui.talk.scrollHeight;
  }
}

// where each card is seen now, inside the grid, so that scrolling the page does not count as a move
function spots(ui) {
  const g = ui.grid.getBoundingClientRect();
  return new Map([...ui.cards].map(([id, c]) => { const r = c.getBoundingClientRect(); return [id, { x: r.left - g.left, y: r.top - g.top, w: r.width }]; }));
}
// the card itself goes at once; a picture of it fades out in its place
function leave(ui, id, from) {
  const c = ui.cards.get(id), at = from.get(id);
  ui.cards.delete(id); c.remove();
  if (calm() || !at) return;
  const ghost = c.cloneNode(true);
  ghost.classList.add('lc-ghost'); ghost.tabIndex = -1; ghost.setAttribute('aria-hidden', 'true');
  Object.assign(ghost.style, { left: at.x + 'px', top: at.y + 'px', width: at.w + 'px' });
  ui.grid.appendChild(ghost);
  ghost.animate([{ opacity: 1, transform: 'none' }, { opacity: 0, transform: 'scale(.95)' }], { duration: 300, easing: 'ease-out', fill: 'forwards' }).onfinish = () => ghost.remove();
}
const EASE = 'cubic-bezier(.3,.1,.1,1)';
function slide(ui, from) {
  const places = JSON.stringify([...ui.grid.querySelectorAll('.lc-col')].map((col) => [...col.children].map((c) => c.dataset.id)));
  if (places === ui.places) return;  // an update every second must not disturb what is moving
  ui.places = places;
  if (calm()) return;
  for (const c of ui.cards.values()) if (c.moving) c.moving.cancel();
  const to = spots(ui);
  for (const [id, c] of ui.cards) {
    const a = from.get(id), b = to.get(id);
    if (!a) { c.moving = c.animate([{ opacity: 0, transform: 'translateY(10px)' }, { opacity: 1, transform: 'none' }], { duration: 420, delay: 180, easing: EASE, fill: 'backwards' }); continue; }
    const x = a.x - b.x, y = a.y - b.y;
    c.moving = Math.abs(x) + Math.abs(y) > 1 ? c.animate([{ transform: `translate(${x}px, ${y}px)` }, { transform: 'none' }], { duration: 520, delay: 100, easing: EASE, fill: 'backwards' }) : null;
  }
}
