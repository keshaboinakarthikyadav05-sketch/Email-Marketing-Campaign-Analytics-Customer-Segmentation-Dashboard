/* Campaign Management Module */

App.loaders.campaigns = async function loadCampaigns() {
  const status = document.getElementById('camp-filter-status').value;
  const params = status ? `?status=${encodeURIComponent(status)}` : '';
  const data = await apiFetch(`/api/campaigns${params}`);

  const tbody = document.getElementById('campaigns-tbody');
  if (!data.campaigns.length) {
    tbody.innerHTML = `<tr><td colspan="8" class="empty-state">No campaigns found. Click "Create Campaign" to add one.</td></tr>`;
    return;
  }

  tbody.innerHTML = data.campaigns.map((c) => {
    const stClass = c.status === 'Completed' ? 'badge-ok' : (c.status === 'Draft' ? 'badge-muted' : (c.status === 'Scheduled' ? 'badge-info' : 'badge-err'));
    return `
      <tr>
        <td>#${c.id}</td>
        <td><strong>${escapeHtml(c.name)}</strong></td>
        <td>${escapeHtml(c.target_audience)}</td>
        <td><span class="badge ${stClass}">${escapeHtml(c.status)}</span></td>
        <td>${c.total_recipients.toLocaleString()}</td>
        <td>${c.sent.toLocaleString()}</td>
        <td>${escapeHtml(c.metric_date || '-')}</td>
        <td>
          <div class="btn-group">
            <button class="btn btn-secondary btn-sm" onclick="openCampaignModal(${c.id})">Edit</button>
            ${c.status === 'Draft' ? `<button class="btn btn-danger btn-sm" onclick="deleteCampaignConfirm(${c.id}, '${escapeHtml(c.name).replace(/'/g, '')}')">Del</button>` : ''}
          </div>
        </td>
      </tr>`;
  }).join('');
};

async function openCampaignModal(id = null) {
  const segRes = await apiFetch('/api/segments');
  const segments = segRes.segments || [];

  let c = {
    name: '', description: '', segment_id: segments[0] ? segments[0].id : '',
    status: 'Draft', metric_date: new Date().toISOString().slice(0, 10),
    sent: 0, delivered: 0, bounced: 0, opened: 0, clicked: 0, conversions: 0,
  };
  if (id) c = await apiFetch(`/api/campaigns/${id}`);

  openModal({
    title: id ? `Edit Campaign #${id}` : 'Create New Campaign',
    wide: true,
    bodyHtml: `
      <div class="alert alert-info">Real email dispatch is not configured. Enter optional <strong>simulated metrics</strong> or leave them at 0 for drafts.</div>
      <div class="form-grid">
        <div class="form-group"><label>Campaign Name *</label><input id="cp-name" value="${escapeHtml(c.name)}" placeholder="e.g. Q1 Tech Digest [Simulated]" /></div>
        <div class="form-group"><label>Status</label>
          <select id="cp-status">
            ${['Draft', 'Scheduled', 'Completed', 'Cancelled'].map((s) => `<option ${c.status === s ? 'selected' : ''}>${s}</option>`).join('')}
          </select>
        </div>
        <div class="form-group"><label>Target Audience Segment</label>
          <select id="cp-segment">
            ${segments.map((s) => `<option value="${s.id}" data-elig="${s.eligible_count}" data-inelig="${s.ineligible_count}" ${String(c.segment_id) === String(s.id) ? 'selected' : ''}>${escapeHtml(s.name)} (${s.eligible_count} eligible / ${s.ineligible_count} excluded)</option>`).join('')}
          </select>
        </div>
        <div class="form-group"><label>Campaign / Metric Date</label><input id="cp-date" type="date" value="${escapeHtml(c.metric_date || '')}" /></div>
      </div>
      <div id="cp-audience-warning"></div>
      <div class="form-group"><label>Description</label><textarea id="cp-desc" rows="2">${escapeHtml(c.description || '')}</textarea></div>
      <h4 style="margin:12px 0 8px; color:var(--navy);">Simulated Performance Metrics</h4>
      <div class="form-grid" style="grid-template-columns: repeat(3, 1fr);">
        <div class="form-group"><label>Sent</label><input id="cp-sent" type="number" min="0" value="${c.sent}" /></div>
        <div class="form-group"><label>Delivered</label><input id="cp-delivered" type="number" min="0" value="${c.delivered}" /></div>
        <div class="form-group"><label>Bounced</label><input id="cp-bounced" type="number" min="0" value="${c.bounced}" /></div>
        <div class="form-group"><label>Opened</label><input id="cp-opened" type="number" min="0" value="${c.opened}" /></div>
        <div class="form-group"><label>Clicked</label><input id="cp-clicked" type="number" min="0" value="${c.clicked}" /></div>
        <div class="form-group"><label>Conversions</label><input id="cp-conv" type="number" min="0" value="${c.conversions}" /></div>
      </div>
    `,
    footerHtml: `
      <button class="btn btn-secondary" onclick="closeModal()">Cancel</button>
      <button class="btn btn-primary" id="cp-save-btn">${id ? 'Update Campaign' : 'Create Campaign'}</button>
    `,
    onOpen: () => {
      const segSel = document.getElementById('cp-segment');
      const warnDiv = document.getElementById('cp-audience-warning');
      const updateWarning = () => {
        const opt = segSel.selectedOptions[0];
        if (!opt) return;
        const inelig = Number(opt.dataset.inelig || 0);
        const elig = Number(opt.dataset.elig || 0);
        if (inelig > 0) {
          warnDiv.innerHTML = `<div class="alert alert-warning"><strong>Compliance Guard:</strong> ${inelig} ineligible customer(s) in this segment will be excluded. Eligible recipients: <strong>${elig}</strong>.</div>`;
        } else {
          warnDiv.innerHTML = `<div class="alert alert-success">All ${elig} customers in this segment are eligible to receive emails.</div>`;
        }
      };
      segSel.addEventListener('change', updateWarning);
      updateWarning();

      document.getElementById('cp-save-btn').onclick = async () => {
        const payload = {
          name: document.getElementById('cp-name').value.trim(),
          description: document.getElementById('cp-desc').value.trim(),
          segment_id: segSel.value ? Number(segSel.value) : null,
          status: document.getElementById('cp-status').value,
          metric_date: document.getElementById('cp-date').value,
          sent: Number(document.getElementById('cp-sent').value || 0),
          delivered: Number(document.getElementById('cp-delivered').value || 0),
          bounced: Number(document.getElementById('cp-bounced').value || 0),
          opened: Number(document.getElementById('cp-opened').value || 0),
          clicked: Number(document.getElementById('cp-clicked').value || 0),
          conversions: Number(document.getElementById('cp-conv').value || 0),
        };
        try {
          const res = await apiFetch(id ? `/api/campaigns/${id}` : '/api/campaigns', {
            method: id ? 'PUT' : 'POST',
            body: JSON.stringify(payload),
          });
          toast(res.warning || res.message, res.warning ? 'warning' : 'success');
          closeModal();
          await App.loaders.campaigns();
        } catch (err) {
          toast(err.message, 'error');
        }
      };
    },
  });
}

function deleteCampaignConfirm(id, name) {
  confirmDialog(
    'Delete Draft Campaign',
    `Are you sure you want to delete draft campaign "${name}"?`,
    async () => {
      try {
        const res = await apiFetch(`/api/campaigns/${id}`, { method: 'DELETE' });
        toast(res.message, 'success');
        await App.loaders.campaigns();
      } catch (err) {
        toast(err.message, 'error');
      }
    },
    'Delete Draft',
    true
  );
}

document.addEventListener('DOMContentLoaded', () => {
  document.getElementById('camp-filter-status').addEventListener('change', () => App.loaders.campaigns());
  document.getElementById('new-campaign-btn').addEventListener('click', () => openCampaignModal(null));
});
