/* Dashboard Overview Module */

const CHART_COLORS = [
  '#1d63dc', '#0f9d6b', '#d9820b', '#6b4cd9', '#d63d4c',
  '#0891b2', '#4f46e5', '#65a30d', '#ea580c', '#64748b',
];

App.loaders.dashboard = async function loadDashboard() {
  const data = await apiFetch('/api/analytics/dashboard');
  const k = data.kpis;

  document.getElementById('kpi-total-customers').textContent = k.total_customers.toLocaleString();
  document.getElementById('kpi-quality-score').textContent = `Quality Score: ${k.quality_score.toFixed(2)}%`;
  document.getElementById('kpi-valid-emails').textContent = k.valid_emails.toLocaleString();
  document.getElementById('kpi-invalid-emails').textContent = k.invalid_emails.toLocaleString();
  document.getElementById('kpi-duplicate-records').textContent = k.duplicate_records.toLocaleString();
  document.getElementById('kpi-active-subscribers').textContent = k.active_subscribers.toLocaleString();
  document.getElementById('kpi-total-campaigns').textContent = k.total_campaigns.toLocaleString();

  // 1. City distribution
  destroyChart('dashCity');
  App.charts.dashCity = new Chart(document.getElementById('chart-city'), {
    type: 'bar',
    data: {
      labels: data.distributions.by_city.map((d) => d.label),
      datasets: [{
        label: 'Customers',
        data: data.distributions.by_city.map((d) => d.count),
        backgroundColor: '#1d63dc',
        borderRadius: 6,
      }],
    },
    options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } } },
  });

  // 2. Interest distribution
  destroyChart('dashInterest');
  App.charts.dashInterest = new Chart(document.getElementById('chart-interest'), {
    type: 'doughnut',
    data: {
      labels: data.distributions.by_interest.map((d) => d.label),
      datasets: [{
        data: data.distributions.by_interest.map((d) => d.count),
        backgroundColor: CHART_COLORS,
      }],
    },
    options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: 'right' } } },
  });

  // 3. Subscribed vs Unsubscribed
  destroyChart('dashSub');
  App.charts.dashSub = new Chart(document.getElementById('chart-subscription'), {
    type: 'pie',
    data: {
      labels: data.distributions.subscription_split.map((d) => d.label),
      datasets: [{
        data: data.distributions.subscription_split.map((d) => d.count),
        backgroundColor: ['#0f9d6b', '#d63d4c', '#d9820b'],
      }],
    },
    options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: 'bottom' } } },
  });

  // 4. Email delivery performance
  const dt = data.delivery_totals;
  destroyChart('dashDelivery');
  App.charts.dashDelivery = new Chart(document.getElementById('chart-delivery'), {
    type: 'bar',
    data: {
      labels: ['Sent', 'Delivered', 'Bounced', 'Opened', 'Clicked', 'Conversions'],
      datasets: [{
        label: 'Emails (Simulated)',
        data: [dt.sent, dt.delivered, dt.bounced, dt.opened, dt.clicked, dt.conversions],
        backgroundColor: ['#1d63dc', '#0f9d6b', '#d63d4c', '#0891b2', '#d9820b', '#6b4cd9'],
        borderRadius: 6,
      }],
    },
    options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } } },
  });

  // 5. Campaign performance comparison
  const activeCamps = data.campaigns.filter((c) => c.sent > 0);
  destroyChart('dashCompare');
  App.charts.dashCompare = new Chart(document.getElementById('chart-camp-compare'), {
    type: 'bar',
    data: {
      labels: activeCamps.map((c) => c.name.replace(' [Simulated]', '')),
      datasets: [
        { label: 'Delivery %', data: activeCamps.map((c) => c.delivery_rate), backgroundColor: '#1d63dc' },
        { label: 'Open %', data: activeCamps.map((c) => c.open_rate), backgroundColor: '#0f9d6b' },
        { label: 'CTR %', data: activeCamps.map((c) => c.click_through_rate), backgroundColor: '#d9820b' },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: { y: { beginAtZero: true, max: 100 } },
    },
  });

  // 6. Monthly campaign trend
  destroyChart('dashMonthly');
  App.charts.dashMonthly = new Chart(document.getElementById('chart-monthly'), {
    type: 'line',
    data: {
      labels: data.monthly_trend.map((m) => m.month),
      datasets: [
        { label: 'Sent', data: data.monthly_trend.map((m) => m.sent), borderColor: '#1d63dc', backgroundColor: 'rgba(29,99,220,0.1)', tension: 0.3, fill: true },
        { label: 'Opened', data: data.monthly_trend.map((m) => m.opened), borderColor: '#0f9d6b', tension: 0.3 },
        { label: 'Clicked', data: data.monthly_trend.map((m) => m.clicked), borderColor: '#d9820b', tension: 0.3 },
      ],
    },
    options: { responsive: true, maintainAspectRatio: false },
  });
};
