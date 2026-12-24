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
