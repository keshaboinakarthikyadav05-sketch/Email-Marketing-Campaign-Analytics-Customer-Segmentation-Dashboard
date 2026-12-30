/* Customer Management Module (CRUD, Search, Filter, Sort, Pagination, CSV/Excel Import) */

const CustState = { page: 1, perPage: 15, searchTimer: null };

function fillSelectOptions(id, items, placeholder) {
  const sel = document.getElementById(id);
  const current = sel.value;
  sel.innerHTML = `<option value="">${placeholder}</option>` +
    items.map((v) => `<option value="${escapeHtml(v)}">${escapeHtml(v)}</option>`).join('');
  if (items.includes(current)) sel.value = current;
}

App.loaders.customers = async function loadCustomers() {
  const search = document.getElementById('cust-search').value.trim();
  const city = document.getElementById('cust-filter-city').value;
  const interest = document.getElementById('cust-filter-interest').value;
  const status = document.getElementById('cust-filter-status').value;
  const [sortBy, sortDir] = document.getElementById('cust-sort').value.split(':');

  const params = new URLSearchParams({
    page: CustState.page,
    per_page: CustState.perPage,
    search, city, interest,
    subscription_status: status,
    sort_by: sortBy,
    sort_dir: sortDir,
  });

  const data = await apiFetch(`/api/customers?${params.toString()}`);
  fillSelectOptions('cust-filter-city', data.filters.cities, 'All Cities');
  fillSelectOptions('cust-filter-interest', data.filters.interests, 'All Interests');
  fillSelectOptions('cust-filter-status', data.filters.subscription_statuses, 'All Statuses');

  const tbody = document.getElementById('customers-tbody');
  if (!data.items.length) {
    tbody.innerHTML = `<tr><td colspan="10" class="empty-state">No customers match your search or filters.</td></tr>`;
  } else {
    tbody.innerHTML = data.items.map((c) => {
      const subBadge = c.subscription_status === 'Subscribed'
        ? 'badge-ok'
        : (c.subscription_status === 'Unsubscribed' ? 'badge-err' : 'badge-warn');
      const eligBadge = c.marketing_eligible ? 'badge-ok' : 'badge-muted';
      return `
        <tr>
          <td>#${c.id}</td>
          <td>${escapeHtml(c.full_name || '(Missing)')}</td>
          <td>${escapeHtml(c.email || '(Missing)')} ${c.email && !c.email_valid ? '<span class="badge badge-err">Invalid</span>' : ''}</td>
          <td>${c.age !== null && c.age !== undefined ? escapeHtml(c.age) : '-'}</td>
          <td>${escapeHtml(c.city || '-')}</td>
          <td>${escapeHtml(c.interest || '(Missing)')}</td>
          <td><span class="badge ${subBadge}">${escapeHtml(c.subscription_status || 'Missing')}</span></td>
          <td><span class="badge ${eligBadge}" title="${escapeHtml((c.eligibility_reasons || []).join('; '))}">${c.marketing_eligible ? 'Eligible' : 'Excluded'}</span></td>
          <td>${escapeHtml(c.date_added || '-')}</td>
          <td>
            <div class="btn-group">
              <button class="btn btn-secondary btn-sm" onclick="viewCustomer(${c.id})">View</button>
              <button class="btn btn-secondary btn-sm" onclick="openCustomerForm(${c.id})">Edit</button>
              <button class="btn btn-danger btn-sm" onclick="deleteCustomerConfirm(${c.id}, '${escapeHtml(c.full_name || 'this customer').replace(/'/g, '')}')">Del</button>
            </div>
          </td>
        </tr>`;
    }).join('');
  }

  // Pagination
  const pg = data.pagination;
  document.getElementById('customers-pagination').innerHTML = `
    <span>Showing page <strong>${pg.page}</strong> of <strong>${pg.total_pages}</strong> (${pg.total} total records)</span>
    <div class="btn-group">
      <button class="btn btn-secondary btn-sm" ${pg.page <= 1 ? 'disabled' : ''} onclick="CustState.page=${pg.page - 1}; App.loaders.customers();">Prev</button>
      <button class="btn btn-secondary btn-sm" ${pg.page >= pg.total_pages ? 'disabled' : ''} onclick="CustState.page=${pg.page + 1}; App.loaders.customers();">Next</button>
    </div>
  `;
};

async function viewCustomer(id) {
  const c = await apiFetch(`/api/customers/${id}`);
  openModal({
    title: `Customer #${c.id} Details`,
    bodyHtml: `
      <div class="detail-grid">
        <div class="detail-item"><label>Full Name</label><span>${escapeHtml(c.full_name || '(Missing)')}</span></div>
        <div class="detail-item"><label>Email</label><span>${escapeHtml(c.email || '(Missing)')}</span></div>
        <div class="detail-item"><label>Age</label><span>${c.age ?? '-'}</span></div>
        <div class="detail-item"><label>Gender</label><span>${escapeHtml(c.gender || '-')}</span></div>
        <div class="detail-item"><label>City</label><span>${escapeHtml(c.city || '-')}</span></div>
        <div class="detail-item"><label>Interest</label><span>${escapeHtml(c.interest || '(Missing)')}</span></div>
        <div class="detail-item"><label>Subscription Status</label><span>${escapeHtml(c.subscription_status)}</span></div>
        <div class="detail-item"><label>Activity Status</label><span>${escapeHtml(c.activity_status)}</span></div>
        <div class="detail-item"><label>Consent Status</label><span>${escapeHtml(c.consent_status || 'Pending')}</span></div>
        <div class="detail-item"><label>Consent Date</label><span>${escapeHtml(c.consent_date || '-')}</span></div>
        <div class="detail-item"><label>Unsubscribe Date</label><span>${escapeHtml(c.unsubscribe_date || '-')}</span></div>
        <div class="detail-item"><label>Marketing Eligible</label><span class="badge ${c.marketing_eligible ? 'badge-ok' : 'badge-err'}">${c.marketing_eligible ? 'Yes' : 'No'}</span></div>
      </div>
      ${c.eligibility_reasons && c.eligibility_reasons.length ? `<div class="alert alert-warning" style="margin-top:14px;"><strong>Exclusion Reasons:</strong> ${escapeHtml(c.eligibility_reasons.join('; '))}</div>` : ''}
    `,
    footerHtml: `<button class="btn btn-secondary" onclick="closeModal()">Close</button>`,
  });
}

async function openCustomerForm(id = null) {
  let c = {
    full_name: '', email: '', age: '', gender: '', city: '', interest: '',
    subscription_status: 'Subscribed', activity_status: 'Active',
    date_added: new Date().toISOString().slice(0, 10),
  };
  if (id) c = await apiFetch(`/api/customers/${id}`);

  openModal({
    title: id ? `Edit Customer #${id}` : 'Add New Customer',
    bodyHtml: `
      <form id="customer-form">
        <div class="form-grid">
          <div class="form-group"><label>Full Name *</label><input id="cf-name" required value="${escapeHtml(c.full_name || '')}" /></div>
          <div class="form-group"><label>Email Address *</label><input id="cf-email" type="email" required value="${escapeHtml(c.email || '')}" /></div>
          <div class="form-group"><label>Age</label><input id="cf-age" type="number" min="13" max="110" value="${c.age ?? ''}" /></div>
          <div class="form-group"><label>Gender (Optional)</label>
            <select id="cf-gender">
              <option value="">Prefer not to specify</option>
              ${['Female', 'Male', 'Non-binary', 'Prefer not to say'].map((g) => `<option ${c.gender === g ? 'selected' : ''}>${g}</option>`).join('')}
            </select>
          </div>
          <div class="form-group"><label>City *</label><input id="cf-city" required value="${escapeHtml(c.city || '')}" /></div>
          <div class="form-group"><label>Interest *</label><input id="cf-interest" required value="${escapeHtml(c.interest || '')}" /></div>
          <div class="form-group"><label>Subscription Status</label>
            <select id="cf-sub">
              <option value="Subscribed" ${c.subscription_status === 'Subscribed' ? 'selected' : ''}>Subscribed</option>
              <option value="Unsubscribed" ${c.subscription_status === 'Unsubscribed' ? 'selected' : ''}>Unsubscribed</option>
            </select>
          </div>
          <div class="form-group"><label>Activity Status</label>
            <select id="cf-act">
              ${['Active', 'Inactive', 'New'].map((a) => `<option ${c.activity_status === a ? 'selected' : ''}>${a}</option>`).join('')}
            </select>
          </div>
          <div class="form-group"><label>Date Added</label><input id="cf-date" type="date" value="${escapeHtml(c.date_added || '')}" /></div>
        </div>
      </form>
    `,
    footerHtml: `
      <button class="btn btn-secondary" onclick="closeModal()">Cancel</button>
      <button class="btn btn-primary" id="cf-save-btn">${id ? 'Save Changes' : 'Add Customer'}</button>
    `,
    onOpen: () => {
      document.getElementById('cf-save-btn').onclick = async () => {
        const payload = {
          full_name: document.getElementById('cf-name').value.trim(),
          email: document.getElementById('cf-email').value.trim(),
          age: document.getElementById('cf-age').value === '' ? null : Number(document.getElementById('cf-age').value),
          gender: document.getElementById('cf-gender').value || null,
          city: document.getElementById('cf-city').value.trim(),
          interest: document.getElementById('cf-interest').value.trim(),
          subscription_status: document.getElementById('cf-sub').value,
          activity_status: document.getElementById('cf-act').value,
          date_added: document.getElementById('cf-date').value,
        };
        try {
          const res = await apiFetch(id ? `/api/customers/${id}` : '/api/customers', {
            method: id ? 'PUT' : 'POST',
            body: JSON.stringify(payload),
          });
          toast(res.message, 'success');
          closeModal();
          await App.loaders.customers();
        } catch (err) {
          toast(err.message, 'error');
        }
      };
    },
  });
}

function deleteCustomerConfirm(id, name) {
  confirmDialog(
    'Delete Customer',
    `Are you sure you want to permanently delete ${name} (ID #${id})? This will also remove their consent record.`,
    async () => {
      try {
        const res = await apiFetch(`/api/customers/${id}`, { method: 'DELETE' });
        toast(res.message, 'success');
        await App.loaders.customers();
      } catch (err) {
        toast(err.message, 'error');
      }
    },
    'Delete Customer',
    true
  );
}

function openImportModal() {
  openModal({
    title: 'Import Customers (CSV / Excel)',
    wide: true,
    bodyHtml: `
      <div class="alert alert-info">
        Required columns: <strong>full_name, email, city, interest, subscription_status</strong>.<br/>
        Optional columns: age, gender, activity_status, date_added, consent_status, consent_date.
      </div>
      <div class="form-group">
        <label for="import-file-input">Select CSV or Excel File (.csv, .xlsx, .xls)</label>
        <input type="file" id="import-file-input" accept=".csv,.xlsx,.xls" />
      </div>
      <button class="btn btn-primary" id="import-preview-btn">Validate &amp; Preview File</button>
      <div id="import-preview-area" style="margin-top:16px;"></div>
    `,
    footerHtml: `
      <button class="btn btn-secondary" onclick="closeModal()">Close</button>
      <button class="btn btn-primary hidden" id="import-commit-btn">Import Valid Records</button>
    `,
    onOpen: () => {
      let currentToken = null;
      const previewArea = document.getElementById('import-preview-area');
      const commitBtn = document.getElementById('import-commit-btn');

      document.getElementById('import-preview-btn').onclick = async () => {
        const input = document.getElementById('import-file-input');
        if (!input.files.length) {
          toast('Please select a CSV or Excel file first.', 'warning');
          return;
        }
        const fd = new FormData();
        fd.append('file', input.files[0]);
        previewArea.innerHTML = '<p class="muted">Validating file...</p>';
        commitBtn.classList.add('hidden');
        try {
          const data = await apiFetch('/api/customers/import/preview', { method: 'POST', body: fd });
          currentToken = data.preview_token;
          const s = data.summary;
          previewArea.innerHTML = `
            <div class="kpi-grid four-col" style="margin-bottom:12px;">
              <div class="kpi-card"><span class="kpi-label">Total Rows</span><strong class="kpi-value">${s.total_rows}</strong></div>
              <div class="kpi-card accent-green"><span class="kpi-label">Valid Records</span><strong class="kpi-value">${s.valid_records}</strong></div>
              <div class="kpi-card accent-red"><span class="kpi-label">Rejected / Invalid</span><strong class="kpi-value">${s.invalid_records}</strong></div>
              <div class="kpi-card accent-amber"><span class="kpi-label">Duplicates / Missing</span><strong class="kpi-value">${s.duplicate_records} / ${s.missing_data_records}</strong></div>
            </div>
            ${data.error_report_available ? `<div class="alert alert-warning">Some rows were rejected and will NOT be silently discarded. <a href="${data.error_report_url}" target="_blank"><strong>Download Error Report (CSV)</strong></a></div>` : ''}
            <div class="table-responsive" style="max-height:280px; overflow-y:auto;">
              <table class="data-table">
                <thead><tr><th>Row</th><th>Name</th><th>Email</th><th>City</th><th>Interest</th><th>Status</th><th>Check</th></tr></thead>
                <tbody>
                  ${data.preview_rows.map((r) => `
                    <tr>
                      <td>${r.row_number}</td>
                      <td>${escapeHtml(r.full_name)}</td>
                      <td>${escapeHtml(r.email)}</td>
                      <td>${escapeHtml(r.city)}</td>
                      <td>${escapeHtml(r.interest)}</td>
                      <td><span class="badge ${r.import_status === 'Valid' ? 'badge-ok' : 'badge-err'}">${r.import_status}</span></td>
                      <td>${escapeHtml(r.reasons || 'OK')}</td>
                    </tr>`).join('')}
                </tbody>
              </table>
            </div>
          `;
          if (s.valid_records > 0) {
            commitBtn.textContent = `Import ${s.valid_records} Valid Record(s)`;
            commitBtn.classList.remove('hidden');
          }
        } catch (err) {
          previewArea.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
        }
      };

      commitBtn.onclick = async () => {
        if (!currentToken) return;
        commitBtn.disabled = true;
        try {
          const res = await apiFetch('/api/customers/import/commit', {
            method: 'POST',
            body: JSON.stringify({ preview_token: currentToken }),
          });
          toast(res.message, 'success');
          closeModal();
          await App.loaders.customers();
        } catch (err) {
          toast(err.message, 'error');
          commitBtn.disabled = false;
        }
      };
    },
  });
}

document.addEventListener('DOMContentLoaded', () => {
  document.getElementById('cust-search').addEventListener('input', () => {
    clearTimeout(CustState.searchTimer);
    CustState.searchTimer = setTimeout(() => { CustState.page = 1; App.loaders.customers(); }, 280);
  });
  ['cust-filter-city', 'cust-filter-interest', 'cust-filter-status', 'cust-sort'].forEach((id) => {
    document.getElementById(id).addEventListener('change', () => { CustState.page = 1; App.loaders.customers(); });
  });
  document.getElementById('add-customer-btn').addEventListener('click', () => openCustomerForm(null));
  document.getElementById('open-import-btn').addEventListener('click', openImportModal);
});
