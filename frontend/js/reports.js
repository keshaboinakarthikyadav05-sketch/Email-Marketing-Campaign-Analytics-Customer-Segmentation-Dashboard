/* Reports Module */

App.loaders.reports = async function loadReports() {
  const data = await apiFetch('/api/reports/catalog');
  const grid = document.getElementById('reports-grid');

  grid.innerHTML = data.reports.map((r) => `
    <div class="report-card">
      <div>
        <h3>${escapeHtml(r.title)}</h3>
        <p>${escapeHtml(r.description)}</p>
      </div>
      <div>
        <div class="report-meta" style="margin-bottom:10px;">Live DB Records: ${r.record_count.toLocaleString()}</div>
        <div class="btn-group">
          <button class="btn btn-primary btn-sm" onclick="downloadReport('${r.key}', 'csv')">Download CSV</button>
          <button class="btn btn-secondary btn-sm" onclick="downloadReport('${r.key}', 'xlsx')">Download Excel</button>
        </div>
      </div>
    </div>
  `).join('');
};

function downloadReport(key, format) {
  toast(`Generating ${format.toUpperCase()} report...`, 'info');
  window.location.href = `/api/reports/download/${encodeURIComponent(key)}?format=${encodeURIComponent(format)}`;
}
