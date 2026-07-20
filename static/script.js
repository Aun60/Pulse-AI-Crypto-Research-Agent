let allCoins = [];

async function fetchCoins() {
  try {
    const res = await fetch('/api/coins');
    allCoins = await res.json();
    renderTicker(allCoins);
    applyFilter();
  } catch (e) {
    console.error('Failed to fetch coins', e);
  }
}

async function fetchInsights() {
  try {
    const res = await fetch('/api/insights');
    const data = await res.json();
    document.getElementById('insightsText').textContent = data.insight;
  } catch (e) {
    document.getElementById('insightsText').textContent = 'AI analysis unavailable right now.';
  }
}

function renderTicker(coins) {
  const track = document.getElementById('tickerTrack');
  track.innerHTML = coins.slice(0, 20).map(c => {
    const cls = c.change_24h >= 0 ? 'up' : 'down';
    const arrow = c.change_24h >= 0 ? '▲' : '▼';
    return `<span>${c.symbol} $${c.price.toLocaleString()} <span class="${cls}">${arrow} ${Math.abs(c.change_24h).toFixed(2)}%</span></span>`;
  }).join('');
}

function renderGrid(coins) {
  const grid = document.getElementById('coinsGrid');
  const noResults = document.getElementById('noResults');

  if (coins.length === 0) {
    grid.innerHTML = '';
    noResults.style.display = 'block';
    return;
  }
  noResults.style.display = 'none';

  grid.innerHTML = coins.map(c => {
    const isUp = c.change_24h >= 0;
    return `
      <div class="coin-card" data-id="${c.id}">
        <div class="coin-top">
          <img src="${c.image}" alt="${c.name}" loading="lazy">
          <div>
            <div class="coin-name">${c.name}</div>
            <div class="coin-symbol">${c.symbol}</div>
          </div>
        </div>
        <div class="coin-price">$${c.price.toLocaleString(undefined, {maximumFractionDigits: c.price < 1 ? 6 : 2})}</div>
        <span class="coin-change ${isUp ? 'up' : 'down'}">${isUp ? '▲' : '▼'} ${Math.abs(c.change_24h).toFixed(2)}%</span>
      </div>
    `;
  }).join('');

  document.querySelectorAll('.coin-card').forEach(card => {
    card.addEventListener('click', () => openModal(card.dataset.id));
  });
}

function applyFilter() {
  const query = document.getElementById('searchInput').value.trim().toLowerCase();
  const filtered = query
    ? allCoins.filter(c => c.name.toLowerCase().includes(query) || c.symbol.toLowerCase().includes(query))
    : allCoins;

  document.getElementById('searchCount').textContent = query ? `${filtered.length} result${filtered.length !== 1 ? 's' : ''}` : '';
  renderGrid(filtered);
}

function fmt(num, decimals = 2) {
  if (num === null || num === undefined) return '—';
  return Number(num).toLocaleString(undefined, { maximumFractionDigits: decimals });
}

async function openModal(coinId) {
  const backdrop = document.getElementById('modalBackdrop');
  const content = document.getElementById('modalContent');
  content.innerHTML = 'Loading…';
  backdrop.classList.add('active');

  try {
    const res = await fetch(`/api/coin/${coinId}`);
    const c = await res.json();
    const isUp = (c.change_24h ?? 0) >= 0;

    content.innerHTML = `
      <div class="modal-header">
        <img src="${c.image}" alt="${c.name}">
        <div>
          <h2>${c.name}</h2>
          <span>${c.symbol} · Rank #${c.market_cap_rank ?? '—'}</span>
        </div>
      </div>
      <div class="modal-price">$${fmt(c.price, c.price < 1 ? 6 : 2)}</div>
      <span class="coin-change ${isUp ? 'up' : 'down'}">${isUp ? '▲' : '▼'} ${Math.abs(c.change_24h ?? 0).toFixed(2)}% (24h)</span>
      <p class="modal-desc">${c.description || 'No description available.'}</p>
      <div class="modal-stats">
        <div><div class="stat-label">Market Cap</div><div class="stat-value">$${fmt(c.market_cap, 0)}</div></div>
        <div><div class="stat-label">24h High / Low</div><div class="stat-value">$${fmt(c.high_24h)} / $${fmt(c.low_24h)}</div></div>
        <div><div class="stat-label">Circulating Supply</div><div class="stat-value">${fmt(c.circulating_supply, 0)} ${c.symbol}</div></div>
        <div><div class="stat-label">Max Supply</div><div class="stat-value">${c.max_supply ? fmt(c.max_supply, 0) : '∞'}</div></div>
        <div><div class="stat-label">All-Time High</div><div class="stat-value">$${fmt(c.ath)}</div></div>
        <div><div class="stat-label">7d Change</div><div class="stat-value">${fmt(c.change_7d)}%</div></div>
      </div>
    `;
  } catch (e) {
    content.innerHTML = '<p class="modal-desc">Failed to load coin details.</p>';
  }
}

function closeModal() {
  document.getElementById('modalBackdrop').classList.remove('active');
}

document.getElementById('modalClose').addEventListener('click', closeModal);
document.getElementById('modalBackdrop').addEventListener('click', (e) => {
  if (e.target.id === 'modalBackdrop') closeModal();
});
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') closeModal();
});
document.getElementById('searchInput').addEventListener('input', applyFilter);

fetchCoins();
fetchInsights();
setInterval(fetchCoins, 30000);
setInterval(fetchInsights, 300000);