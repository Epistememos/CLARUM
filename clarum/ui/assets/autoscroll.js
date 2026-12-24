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
