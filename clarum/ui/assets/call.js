// The board of a live call. The same card stays the same element between updates, so when one leaves, the cards below it in its
// column slide up instead of being redrawn. All text is inserted with textContent.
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
  return { bar, key, think, grid, closed, talk, cards: new Map(), lines: '', shut: '', gone: new Set() };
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
  const before = new Map([...ui.cards].map(([id, c]) => [id, c.getBoundingClientRect().top]));
  const open = new Set(data.columns.flat().map((c) => c.id));
  for (const id of ui.gone) if (!open.has(id)) ui.gone.delete(id);
  for (const [id, c] of ui.cards) if (!open.has(id)) { c.remove(); ui.cards.delete(id); }
  data.columns.forEach((cards, i) => {
    const column = ui.grid.children[i];
    cards.filter((q) => !ui.gone.has(q.id)).forEach((q, row) => {
      let c = ui.cards.get(q.id);
      if (!c) {
        c = el('button');
        c.type = 'button'; c.title = 'click when it is answered or not needed';
        c.append(el('span', 'q', q.text), el('span', 'w'), el('span', 'x', '×'));
        c.onclick = () => { const from = tops(ui); ui.gone.add(q.id); c.remove(); ui.cards.delete(q.id); slide(ui, from); ui.send('close', q.id); };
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
      const row = el('div', who === 'you' ? 'you' : who === 'room' ? 'room' : 'expert');
      row.append(el('span', 'at', at), el('span', 'who', who === 'room' ? '' : who), el('span', 's', text));
      return row;
    }) : [el('span', 'who', 'what is said appears here, a few seconds after each pause.')]));
    if (atEnd) ui.talk.scrollTop = ui.talk.scrollHeight;
  }
}

const tops = (ui) => new Map([...ui.cards].map(([id, c]) => [id, c.getBoundingClientRect().top]));
function slide(ui, from) {
  if (calm()) return;
  for (const [id, c] of ui.cards) {
    if (!from.has(id)) { c.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 350 }); continue; }
    const d = from.get(id) - c.getBoundingClientRect().top;
    if (Math.abs(d) > 1) c.animate([{ transform: `translateY(${d}px)` }, { transform: 'none' }], { duration: 380, easing: 'cubic-bezier(.2,.7,.2,1)' });
  }
}
