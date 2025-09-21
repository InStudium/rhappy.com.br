(function () {
  const params = new URLSearchParams(location.search);
  const key = params.get('k');
  const titleEl = document.getElementById('title');
  const dateEl = document.getElementById('date');
  const durEl = document.getElementById('duration');
  const audioEl = document.getElementById('player');
  const iframeEl = document.getElementById('reader');
  const prevA = document.getElementById('prev');
  const nextA = document.getElementById('next');
  const themeBtn = document.getElementById('theme');

  async function loadCatalog() {
    const res = await fetch('/assets/catalog.json', { cache: 'no-store' });
    const catalog = await res.json();
    const episodes = (catalog.episodes || []).slice().sort(sortByDateTitle);
    const index = findIndex(episodes);
    const ep = index >= 0 ? episodes[index] : episodes[0];
    render(ep, episodes, index);
  }

  function findIndex(episodes) {
    if (!key) return -1;
    return episodes.findIndex(ep => normalizeKey(ep) === key);
  }

  function normalizeKey(ep) {
    // Build key from title similar to filename safe
    return (ep.title || '').toLowerCase().replace(/[^a-z0-9\-_. ]+/gi, '').replace(/\s+/g, '_');
  }

  function render(ep, episodes, idx) {
    if (!ep) return;
    titleEl.textContent = ep.title || 'Episódio';
    dateEl.textContent = new Date(ep.date || Date.now()).toLocaleDateString('pt-BR');
    durEl.textContent = ep.duration ? ` • ${formatDuration(ep.duration)}` : '';
    audioEl.src = Array.isArray(ep.audio) ? ep.audio[0] : ep.audio || '';
    iframeEl.src = buildReaderSrc(ep.text || '');

    const prevIdx = idx > 0 ? idx - 1 : null;
    const nextIdx = idx >= 0 && idx < episodes.length - 1 ? idx + 1 : null;
    if (prevIdx !== null) {
      prevA.href = '/leitura.html?k=' + normalizeKey(episodes[prevIdx]);
    } else {
      prevA.style.visibility = 'hidden';
    }
    if (nextIdx !== null) {
      nextA.href = '/leitura.html?k=' + normalizeKey(episodes[nextIdx]);
    } else {
      nextA.style.visibility = 'hidden';
    }
  }

  function formatDuration(seconds) {
    const s = Math.max(0, Math.floor(seconds || 0));
    const m = Math.floor(s / 60);
    const rem = s % 60;
    return `${m}:${String(rem).padStart(2, '0')}`;
  }

  function buildReaderSrc(textUrl) {
    if (!textUrl) return '';
    // Força carregar HTML local diretamente
    return new URL(textUrl, location.origin).toString();
  }

  function sortByDateTitle(a, b) {
    const ad = Date.parse(a.date || '') || 0;
    const bd = Date.parse(b.date || '') || 0;
    if (ad !== bd) return ad - bd; // mais antigos primeiro
    const at = (a.title || '').toString();
    const bt = (b.title || '').toString();
    return at.localeCompare(bt, 'pt-BR');
  }

  themeBtn.addEventListener('click', () => {
    document.body.classList.toggle('light');
    try { localStorage.setItem('theme', document.body.classList.contains('light') ? 'light' : 'dark'); } catch {}
  });
  try {
    if (localStorage.getItem('theme') === 'light') document.body.classList.add('light');
  } catch {}

  loadCatalog();
})();


