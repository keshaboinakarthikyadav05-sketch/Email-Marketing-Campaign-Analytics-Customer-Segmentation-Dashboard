/* Privacy & Compliance Module */

let compTimer = null;

App.loaders.compliance = async function loadCompliance() {
  const search = document.getElementById('comp-search').value.trim();
  const eligibility = document.getElementById('comp-filter').value;
  const params = new URLSearchParams();
  if (search) params.set('search', search);
  if (eligibility) params.set('eligibility', eligibility);

  const [data, logsData] = await Promise.all([
    apiFetch(`/api/compliance/customers?${params.toString()}`),
    apiFetch('/api/compliance/audit-logs?limit=40'),
  ]);

  const s = data.summary;
  document.getElementById('comp-eligible').textContent = s.eligible_count;
  document.getElementById('comp-ineligible').textContent = s.ineligible_count;
  document.getElementById('comp-unsubscribed').textContent = s.unsubscribed_count;
  document.getElementById('comp-pending').textContent = s.pending_consent_count;

  const tbody = document.getElementById('compliance-tbody');
  if (!data.records.length) {
    tbody.innerHTML = `<tr><td colspan="9" class="empty-state">No records match the current filter.</td></tr>`;
  } else {
    tbody.innerHTML = data.records.slice(0, 150).map((r) => `
      <tr>
        <td>#${r.id}</td>
        <td>${escapeHtml(r.full_name || '(Missing)')}</td>
        <td>${escapeHtml(r.email || '(Missing)')}</td>
        <td>${escapeHtml(r.subscription_status)}</td>
        <td><span class="badge ${r.consent_status === 'Granted' ? 'badge-ok' : (r.consent_status === 'Revoked' ? 'badge-err' : 'badge-warn')}">${escapeHtml(r.consent_status || 'Pending')}</span></td>
        <td>${escapeHtml(r.consent_date || '-')}</td>
        <td>${escapeHtml(r.unsubscribe_date || '-')}</td>
        <td><span class="badge ${r.marketing_eligible ? 'badge-ok' : 'badge-err'}" title="${escapeHtml((r.eligibility_reasons || []).join('; '))}">${r.marketing_eligible ? 'Eligible' : 'Excluded'}</span></td>
        <td>
          <div class="btn-group">
            ${r.subscription_status !== 'Unsubscribed'
              ? `<button class="btn btn-danger btn-sm" onclick="unsubscribeConfirm(${r.id})">Unsubscribe</button>`
              : `<button class="btn btn-secondary btn-sm" onclick="updateConsent(${r.id}, 'Granted')">Restore Consent</button>`}
            ${r.consent_status === 'Pending'
              ? `<button class="btn btn-primary btn-sm" onclick="updateConsent(${r.id}, 'Granted')">Grant</button>`
              : ''}
          </div>
        </td>
      </tr>
    `).join('');
  }

  const logsBody = document.getElementById('audit-logs-tbody');
  if (!logsData.logs.length) {
    logsBody.innerHTML = `<tr><td colspan="5" class="empty-state">No audit logs recorded yet.</td></tr>`;
  } else {
    logsBody.innerHTML = logsData.logs.map((l) => `
      <tr>
        <td>${escapeHtml(l.created_at)}</td>
        <td>${escapeHtml(l.username || 'system')}</td>
        <td>${escapeHtml(l.entity_type)}${l.entity_id ? ` #${escapeHtml(l.entity_id)}` : ''}</td>
        <td><span class="badge badge-info">${escapeHtml(l.action)}</span></td>
        <td>${escapeHtml(l.details)}</td>
      </tr>
    `).join('');
  }
};

function unsubscribeConfirm(id) {
  confirmDialog(
    'Unsubscribe Customer',
    `Unsubscribe customer #${id} and revoke marketing consent? They will be immediately excluded from eligible audiences.`,
    async () => {
      try {
        const res = await apiFetch(`/api/compliance/customers/${id}/unsubscribe`, { method: 'POST' });
        toast(res.message, 'success');
        await App.loaders.compliance();
      } catch (err) {
        toast(err.message, 'error');
      }
    },
    'Unsubscribe',
    true
  );
}

async function updateConsent(id, status) {
  try {
    const res = await apiFetch(`/api/compliance/customers/${id}/consent`, {
      method: 'PUT',
      body: JSON.stringify({ consent_status: status, consent_source: 'Admin Review' }),
    });
    toast(res.message, 'success');
    await App.loaders.compliance();
  } catch (err) {
    toast(err.message, 'error');
  }
}

document.addEventListener('DOMContentLoaded', () => {
  document.getElementById('comp-search').addEventListener('input', () => {
    clearTimeout(compTimer);
    compTimer = setTimeout(() => App.loaders.compliance(), 280);
  });
  document.getElementById('comp-filter').addEventListener('change', () => App.loaders.compliance());
});
