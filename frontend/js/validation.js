/* Data Validation Module */

App.loaders.validation = async function loadValidation() {
  const issueType = document.getElementById('val-filter-type').value;
  const severity = document.getElementById('val-filter-severity').value;
  const params = new URLSearchParams();
  if (issueType) params.set('issue_type', issueType);
  if (severity) params.set('severity', severity);

  const data = await apiFetch(`/api/validation/run?${params.toString()}`);
  const s = data.summary;

  document.getElementById('val-quality-score').textContent = `${s.quality_score.toFixed(2)}%`;
  document.getElementById('val-clean-count').textContent = `${s.clean_customers} of ${s.total_customers} clean`;
  document.getElementById('val-total-issues').textContent = s.total_issues;
  document.getElementById('val-affected-count').textContent = `${s.affected_customers} affected records`;
  document.getElementById('val-bad-emails').textContent = s.invalid_emails + s.missing_emails;
  document.getElementById('val-duplicates').textContent = s.duplicate_records;

  const tbody = document.getElementById('validation-tbody');
  if (!data.issues.length) {
    tbody.innerHTML = `<tr><td colspan="7" class="empty-state">No validation issues found for the selected filters.</td></tr>`;
    return;
  }

  tbody.innerHTML = data.issues.map((i) => {
    const sevClass = i.severity === 'High' ? 'badge-err' : (i.severity === 'Medium' ? 'badge-warn' : 'badge-info');
    return `
      <tr>
        <td>#${i.customer_id}</td>
        <td>${escapeHtml(i.customer_name)}</td>
        <td>${escapeHtml(i.email)}</td>
        <td><strong>${escapeHtml(i.issue_type)}</strong></td>
        <td>${escapeHtml(i.validation_issue)}</td>
        <td><span class="badge ${sevClass}">${escapeHtml(i.severity)}</span></td>
        <td>${escapeHtml(i.suggested_correction)}</td>
      </tr>`;
  }).join('');
};

document.addEventListener('DOMContentLoaded', () => {
  document.getElementById('val-run-btn').addEventListener('click', () => App.loaders.validation());
  document.getElementById('val-filter-type').addEventListener('change', () => App.loaders.validation());
  document.getElementById('val-filter-severity').addEventListener('change', () => App.loaders.validation());
  document.getElementById('val-export-csv-btn').addEventListener('click', () => {
    window.location.href = '/api/validation/export?format=csv';
  });
  document.getElementById('val-export-xlsx-btn').addEventListener('click', () => {
    window.location.href = '/api/validation/export?format=xlsx';
  });
});
