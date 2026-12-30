/* Campaign Performance Analytics Module */

App.loaders.analytics = async function loadAnalytics() {
  const selectEl = document.getElementById('analytics-campaign-select');
  const selectedId = selectEl.value;
  const query = selectedId ? `?campaign_id=${selectedId}` : '';

  const data = await apiFetch(`/api/analytics/campaigns${query}`);

  // Populate dropdown preserving selection
  const curVal = selectEl.value;
  selectEl.innerHTML = `<option value="">All Campaigns (Combined)</option>` +
    data.campaigns.map((c) => `<option value="${c.id}">${escapeHtml(c.name)}</option>`).join('');
  selectEl.value = curVal;

  const t = data.totals;
  document.getElementById('ana-delivery-rate').textContent = `${t.delivery_rate.toFixed(2)}%`;
  document.getElementById('ana-delivery-sub').textContent = `${t.delivered.toLocaleString()} / ${t.sent.toLocaleString()} sent`;
  document.getElementById('ana-bounce-rate').textContent = `${t.bounce_rate.toFixed(2)}%`;
  document.getElementById('ana-bounce-sub').textContent = `${t.bounced.toLocaleString()} bounced`;
  document.getElementById('ana-open-rate').textContent = `${t.open_rate.toFixed(2)}%`;
  document.getElementById('ana-open-sub').textContent = `${t.opened.toLocaleString()} opened`;
  document.getElementById('ana-ctr').textContent = `${t.click_through_rate.toFixed(2)}%`;
  document.getElementById('ana-ctr-sub').textContent = `${t.clicked.toLocaleString()} clicked`;
  document.getElementById('ana-conv-rate').textContent = `${t.conversion_rate.toFixed(2)}%`;
  document.getElementById('ana-conv-sub').textContent = `${t.conversions.toLocaleString()} conversions`;

  const displayCamps = data.selected_campaign ? [data.selected_campaign] : data.campaigns;
  const activeCamps = displayCamps.filter((c) => c.sent > 0);
  const labels = activeCamps.map((c) => c.name.replace(' [Simulated]', ''));

  // 1. Bar chart
  destroyChart('anaBar');
  App.charts.anaBar = new Chart(document.getElementById('ana-chart-bar'), {
    type: 'bar',
    data: {
      labels,
      datasets: [
        { label: 'Sent', data: activeCamps.map((c) => c.sent), backgroundColor: '#1d63dc' },
        { label: 'Delivered', data: activeCamps.map((c) => c.delivered), backgroundColor: '#0f9d6b' },
        { label: 'Opened', data: activeCamps.map((c) => c.opened), backgroundColor: '#0891b2' },
        { label: 'Clicked', data: activeCamps.map((c) => c.clicked), backgroundColor: '#d9820b' },
      ],
    },
    options: { responsive: true, maintainAspectRatio: false },
  });

  // 2. Delivery vs Bounce
  destroyChart('anaDelBounce');
  App.charts.anaDelBounce = new Chart(document.getElementById('ana-chart-delivery-bounce'), {
    type: 'doughnut',
    data: {
      labels: ['Delivered', 'Bounced'],
      datasets: [{ data: [t.delivered, t.bounced], backgroundColor: ['#0f9d6b', '#d63d4c'] }],
    },
    options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: 'bottom' } } },
  });

  // 3. Open & Click Performance (%)
  destroyChart('anaOpenClick');
  App.charts.anaOpenClick = new Chart(document.getElementById('ana-chart-open-click'), {
    type: 'bar',
    data: {
      labels,
      datasets: [
        { label: 'Open Rate %', data: activeCamps.map((c) => c.open_rate), backgroundColor: '#0f9d6b' },
        { label: 'CTR %', data: activeCamps.map((c) => c.click_through_rate), backgroundColor: '#d9820b' },
        { label: 'Conv. Rate %', data: activeCamps.map((c) => c.conversion_rate), backgroundColor: '#6b4cd9' },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: { y: { beginAtZero: true } },
    },
  });

  // 4. Monthly Performance Trend
  destroyChart('anaMonthly');
  App.charts.anaMonthly = new Chart(document.getElementById('ana-chart-monthly'), {
    type: 'line',
    data: {
      labels: data.monthly_trend.map((m) => m.month),
      datasets: [
        { label: 'Delivery Rate %', data: data.monthly_trend.map((m) => m.delivery_rate), borderColor: '#1d63dc', tension: 0.3 },
        { label: 'Open Rate %', data: data.monthly_trend.map((m) => m.open_rate), borderColor: '#0f9d6b', tension: 0.3 },
        { label: 'CTR %', data: data.monthly_trend.map((m) => m.click_through_rate), borderColor: '#d9820b', tension: 0.3 },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: { y: { beginAtZero: true, max: 100 } },
    },
  });

  // Table
  const tbody = document.getElementById('analytics-tbody');
  if (!displayCamps.length) {
    tbody.innerHTML = `<tr><td colspan="12" class="empty-state">No campaign records available.</td></tr>`;
    return;
  }
  tbody.innerHTML = displayCamps.map((c) => `
    <tr>
      <td><strong>${escapeHtml(c.name)}</strong></td>
      <td>${c.sent.toLocaleString()}</td>
      <td>${c.delivered.toLocaleString()}</td>
      <td>${c.bounced.toLocaleString()}</td>
      <td>${c.opened.toLocaleString()}</td>
      <td>${c.clicked.toLocaleString()}</td>
      <td>${c.conversions.toLocaleString()}</td>
      <td>${c.delivery_rate.toFixed(2)}%</td>
      <td>${c.bounce_rate.toFixed(2)}%</td>
      <td>${c.open_rate.toFixed(2)}%</td>
      <td>${c.click_through_rate.toFixed(2)}%</td>
      <td>${c.conversion_rate.toFixed(2)}%</td>
    </tr>
  `).join('');
};

document.addEventListener('DOMContentLoaded', () => {
  document.getElementById('analytics-campaign-select').addEventListener('change', () => App.loaders.analytics());
});
