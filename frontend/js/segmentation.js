/* Audience Segmentation Module */

const SegState = { selectedId: null, segments: [], eligibleOnly: true };

App.loaders.segmentation = async function loadSegmentation() {
  const data = await apiFetch('/api/segments');
  SegState.segments = data.segments;
  const listEl = document.getElementById('segments-list');

  if (!data.segments.length) {
    listEl.innerHTML = `<div class="empty-state">No segments available. Create a custom segment to get started.</div>`;
    return;
  }

  listEl.innerHTML = data.segments.map((s) => `
    <div class="segment-item ${SegState.selectedId === s.id ? 'active' : ''}" onclick="selectSegment(${s.id})">
      <h4>${escapeHtml(s.name)} ${s.is_predefined ? '<span class="badge badge-info">Predefined</span>' : '<span class="badge badge-muted">Custom</span>'}</h4>
      <p>${escapeHtml(s.conditions_text)}</p>
      <div class="segment-stats">
        <span class="badge badge-ok">${s.eligible_count} Eligible</span>
        <span class="badge badge-muted">${s.total_matched} Matched</span>
        ${s.ineligible_count > 0 ? `<span class="badge badge-warn">${s.ineligible_count} Excluded</span>` : ''}
      </div>
    </div>
  `).join('');

  if (SegState.selectedId) {
    await selectSegment(SegState.selectedId);
  }
};

async function selectSegment(id) {
  SegState.selectedId = id;
  document.querySelectorAll('.segment-item').forEach((el) => el.classList.remove('active'));
  const data = await apiFetch(`/api/segments/${id}?eligible_only=${SegState.eligibleOnly}`);

  document.getElementById('seg-detail-title').textContent = data.name;
  document.getElementById('seg-detail-actions').innerHTML = `
    <button class="btn btn-secondary btn-sm" onclick="window.location.href='/api/segments/${id}/export?eligible_only=${SegState.eligibleOnly}'">Export CSV</button>
    ${!data.is_predefined ? `
      <button class="btn btn-secondary btn-sm" onclick="openSegmentModal(${id})">Edit</button>
      <button class="btn btn-danger btn-sm" onclick="deleteSegmentConfirm(${id}, '${escapeHtml(data.name).replace(/'/g, '')}')">Delete</button>
    ` : ''}
  `;

  document.getElementById('seg-detail-body').innerHTML = `
    <p class="muted" style="margin-bottom:10px;">${escapeHtml(data.description || '')}</p>
    <div class="alert alert-info"><strong>Conditions:</strong> ${escapeHtml(data.conditions_text)}</div>
    <div class="kpi-grid" style="grid-template-columns: repeat(3, 1fr); margin-bottom:12px;">
      <div class="kpi-card"><span class="kpi-label">Total Matched</span><strong class="kpi-value">${data.total_matched}</strong></div>
      <div class="kpi-card accent-green"><span class="kpi-label">Eligible Audience</span><strong class="kpi-value">${data.eligible_count}</strong></div>
      <div class="kpi-card accent-amber"><span class="kpi-label">Ineligible Excluded</span><strong class="kpi-value">${data.ineligible_count}</strong></div>
    </div>
    ${data.ineligible_count > 0 ? `<div class="alert alert-warning">${data.ineligible_count} matched customer(s) are ineligible (unsubscribed, missing consent, or invalid email) and cannot receive marketing emails.</div>` : ''}
    <div style="margin-bottom:10px;">
      <label style="cursor:pointer; font-size:13px;">
        <input type="checkbox" ${SegState.eligibleOnly ? 'checked' : ''} onchange="SegState.eligibleOnly=this.checked; selectSegment(${id});" />
        Show eligible marketing audience only
      </label>
    </div>
    <div class="table-responsive">
      <table class="data-table">
        <thead><tr><th>ID</th><th>Name</th><th>Email</th><th>City</th><th>Interest</th><th>Age</th><th>Status</th><th>Eligible</th></tr></thead>
        <tbody>
          ${data.members.length ? data.members.map((m) => `
            <tr>
              <td>#${m.id}</td>
              <td>${escapeHtml(m.full_name || '(Missing)')}</td>
              <td>${escapeHtml(m.email || '(Missing)')}</td>
              <td>${escapeHtml(m.city || '-')}</td>
              <td>${escapeHtml(m.interest || '-')}</td>
              <td>${m.age ?? '-'}</td>
              <td>${escapeHtml(m.subscription_status)}</td>
              <td><span class="badge ${m.marketing_eligible ? 'badge-ok' : 'badge-err'}" title="${escapeHtml((m.eligibility_reasons || []).join('; '))}">${m.marketing_eligible ? 'Yes' : 'No'}</span></td>
            </tr>`).join('') : `<tr><td colspan="8" class="empty-state">No customers match this view.</td></tr>`}
        </tbody>
      </table>
    </div>
  `;
  // Highlight active item
  document.querySelectorAll('.segment-item').forEach((el) => {
    if (el.getAttribute('onclick') === `selectSegment(${id})`) el.classList.add('active');
  });
}

function addRuleRow(container, rule = { field: 'city', operator: 'equals', value: '' }) {
  const row = document.createElement('div');
  row.className = 'rule-row';
  row.innerHTML = `
    <select class="select rule-field">
      <option value="city" ${rule.field === 'city' ? 'selected' : ''}>City</option>
      <option value="interest" ${rule.field === 'interest' ? 'selected' : ''}>Interest</option>
      <option value="age_group" ${rule.field === 'age_group' ? 'selected' : ''}>Age Group</option>
      <option value="subscription_status" ${rule.field === 'subscription_status' ? 'selected' : ''}>Subscription Status</option>
      <option value="activity_status" ${rule.field === 'activity_status' ? 'selected' : ''}>Activity Status</option>
    </select>
    <select class="select rule-op">
      <option value="equals" ${rule.operator === 'equals' ? 'selected' : ''}>Equals</option>
      <option value="not_equals" ${rule.operator === 'not_equals' ? 'selected' : ''}>Not Equals</option>
      <option value="contains" ${rule.operator === 'contains' ? 'selected' : ''}>Contains</option>
    </select>
    <input class="input rule-value" placeholder="e.g. Hyderabad, Technology, 25-34" value="${escapeHtml(rule.value || '')}" />
    <button type="button" class="btn btn-danger btn-sm" onclick="this.parentElement.remove()">Remove</button>
  `;
  container.appendChild(row);
}

async function openSegmentModal(id = null) {
  let seg = {
    name: '',
    description: '',
    conditions: { logic: 'AND', rules: [{ field: 'city', operator: 'equals', value: 'Hyderabad' }] },
  };
  if (id) seg = await apiFetch(`/api/segments/${id}`);

  openModal({
    title: id ? 'Edit Custom Segment' : 'Create Custom Segment',
    wide: true,
    bodyHtml: `
      <div class="form-grid">
        <div class="form-group"><label>Segment Name *</label><input id="seg-name" value="${escapeHtml(seg.name)}" placeholder="e.g. Hyderabad Tech Subscribers" /></div>
        <div class="form-group"><label>Combine Rules With</label>
          <select id="seg-logic">
            <option value="AND" ${seg.conditions.logic === 'AND' ? 'selected' : ''}>AND (match all conditions)</option>
            <option value="OR" ${seg.conditions.logic === 'OR' ? 'selected' : ''}>OR (match any condition)</option>
          </select>
        </div>
      </div>
      <div class="form-group"><label>Description</label><input id="seg-desc" value="${escapeHtml(seg.description || '')}" placeholder="Optional description" /></div>
      <div class="form-group">
        <label>Filter Conditions <small class="muted">(Age groups: 18-24, 25-34, 35-44, 45-54, 55+)</small></label>
        <div id="seg-rules-container"></div>
        <div class="btn-group" style="margin-top:8px;">
          <button type="button" class="btn btn-secondary btn-sm" id="add-rule-btn">+ Add Condition</button>
          <button type="button" class="btn btn-secondary btn-sm" id="preview-rule-btn">Preview Match Count</button>
        </div>
      </div>
      <div id="seg-preview-result"></div>
    `,
    footerHtml: `
      <button class="btn btn-secondary" onclick="closeModal()">Cancel</button>
      <button class="btn btn-primary" id="seg-save-btn">${id ? 'Save Segment' : 'Create Segment'}</button>
    `,
    onOpen: () => {
      const rc = document.getElementById('seg-rules-container');
      (seg.conditions.rules || []).forEach((r) => addRuleRow(rc, r));
      document.getElementById('add-rule-btn').onclick = () => addRuleRow(rc);

      const collectConditions = () => {
        const rules = Array.from(rc.querySelectorAll('.rule-row')).map((row) => ({
          field: row.querySelector('.rule-field').value,
          operator: row.querySelector('.rule-op').value,
          value: row.querySelector('.rule-value').value.trim(),
        })).filter((r) => r.value !== '');
        return { logic: document.getElementById('seg-logic').value, rules };
      };

      document.getElementById('preview-rule-btn').onclick = async () => {
        const conditions = collectConditions();
        const res = await apiFetch('/api/segments/preview', {
          method: 'POST',
          body: JSON.stringify({ conditions }),
        });
        document.getElementById('seg-preview-result').innerHTML = `
          <div class="alert alert-info">
            <strong>Preview:</strong> ${res.total_matched} matched | <strong>${res.eligible_count} eligible</strong> | ${res.ineligible_count} ineligible excluded.
          </div>`;
      };

      document.getElementById('seg-save-btn').onclick = async () => {
        const payload = {
          name: document.getElementById('seg-name').value.trim(),
          description: document.getElementById('seg-desc').value.trim(),
          conditions: collectConditions(),
        };
        try {
          const res = await apiFetch(id ? `/api/segments/${id}` : '/api/segments', {
            method: id ? 'PUT' : 'POST',
            body: JSON.stringify(payload),
          });
          toast(res.message, 'success');
          if (!id && res.id) SegState.selectedId = res.id;
          closeModal();
          await App.loaders.segmentation();
        } catch (err) {
          toast(err.message, 'error');
        }
      };
    },
  });
}

function deleteSegmentConfirm(id, name) {
  confirmDialog(
    'Delete Segment',
    `Are you sure you want to delete custom segment "${name}"?`,
    async () => {
      try {
        const res = await apiFetch(`/api/segments/${id}`, { method: 'DELETE' });
        toast(res.message, 'success');
        if (SegState.selectedId === id) {
          SegState.selectedId = null;
          document.getElementById('seg-detail-title').textContent = 'Select a Segment';
          document.getElementById('seg-detail-actions').innerHTML = '';
          document.getElementById('seg-detail-body').innerHTML = '<div class="empty-state">Segment deleted.</div>';
        }
        await App.loaders.segmentation();
      } catch (err) {
        toast(err.message, 'error');
      }
    },
    'Delete Segment',
    true
  );
}

document.addEventListener('DOMContentLoaded', () => {
  document.getElementById('new-segment-btn').addEventListener('click', () => openSegmentModal(null));
});
