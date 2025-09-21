(function () {
  const yearSpan = document.getElementById('year');
  if (yearSpan) yearSpan.textContent = new Date().getFullYear();

  const episodesContainer = document.getElementById('episodes');
  const searchInput = document.getElementById('search');

  /**
   * Load catalog.json and render list
   */
  async function loadCatalog() {
    try {
      const res = await fetch('/assets/catalog.json', { cache: 'no-store' });
      if (!res.ok) throw new Error('Falha ao carregar catálogo');
      const catalog = await res.json();
      const all = (catalog.episodes || []).slice().sort(sortByDateTitle);
      const numbers = buildNumbers(all);
      renderEpisodes(all, numbers);
      setupSearch(all, numbers);
    } catch (err) {
      console.error(err);
      episodesContainer.innerHTML = '<div class="card">Ainda não há episódios publicados.</div>';
    }
  }

  function renderEpisodes(episodes, numbers) {
    if (!episodes.length) {
      episodesContainer.innerHTML = '<div class="card">Ainda não há episódios publicados.</div>';
      return;
    }

    episodesContainer.innerHTML = '';
    for (const ep of episodes) {
      const card = document.createElement('article');
      card.className = 'episode';
      const audioSrc = Array.isArray(ep.audio) ? ep.audio[0] : ep.audio;
      const key = slugify(ep.title || '');
      const num = numbers ? (numbers[key] || '') : '';
      card.innerHTML = `
        ${num ? `<span class="ep-number">Episódio ${num}</span>` : ''}
        <h3>${escapeHtml(ep.title)}</h3>
        <p>${escapeHtml(ep.description || '')}</p>
        <div class="meta">
          <span>${new Date(ep.date || Date.now()).toLocaleDateString('pt-BR')}</span>
          ${ep.duration ? `<span>• ${formatDuration(ep.duration)}</span>` : ''}
        </div>
        <div class="audio-actions">
          ${audioSrc ? `<audio controls preload="none" src="${audioSrc}"></audio>` : ''}
          ${ep.text ? `<div style="display:flex; gap:10px;"><a class=\"cta\" href=\"/leitura.html?k=${key}\">Ler na página</a><a class=\"cta\" href=\"${ep.text}\" target=\"_blank\" rel=\"noopener\">Abrir texto</a></div>` : ''}
        </div>
      `;
      episodesContainer.appendChild(card);
    }
  }

  function setupSearch(all, numbers) {
    if (!searchInput) return;
    searchInput.addEventListener('input', function () {
      const q = this.value.toLowerCase();
      const filtered = all.filter(ep =>
        (ep.title || '').toLowerCase().includes(q) ||
        (ep.description || '').toLowerCase().includes(q)
      );
      renderEpisodes(filtered, numbers);
    });
  }

  function escapeHtml(s) {
    return String(s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#039;');
  }

  function formatDuration(seconds) {
    const s = Math.max(0, Math.floor(seconds || 0));
    const m = Math.floor(s / 60);
    const rem = s % 60;
    return `${m}:${String(rem).padStart(2, '0')}`;
  }

  function slugify(s) {
    return String(s).toLowerCase().replace(/[^a-z0-9\-_. ]+/gi, '').replace(/\s+/g, '_');
  }

  function sortByDateTitle(a, b) {
    const ad = Date.parse(a.date || '') || 0;
    const bd = Date.parse(b.date || '') || 0;
    if (ad !== bd) return ad - bd; // oldest first
    const at = (a.title || '').toString();
    const bt = (b.title || '').toString();
    return at.localeCompare(bt, 'pt-BR');
  }

  function buildNumbers(episodes) {
    const map = Object.create(null);
    episodes.forEach((ep, idx) => {
      const key = slugify(ep.title || '');
      map[key] = idx + 1;
    });
    return map;
  }

  loadCatalog();
})();


