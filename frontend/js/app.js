/* Global App State, Navigation, API Client, CSRF, Modal & Toast Utilities */

const App = {
  csrfToken: '',
  user: null,
  currentView: 'dashboard',
  charts: {},
  viewMeta: {
    dashboard: ['Dashboard Overview', 'Real-time customer data quality, segmentation & simulated campaign performance'],
    customers: ['Customer Management', 'Add, edit, search, filter, sort, and bulk import CSV/Excel customer records'],
    validation: ['Data Validation', 'Automated 7-rule data quality audit without mutating records'],
    segmentation: ['Audience Segmentation', 'Build consent-aware predefined and custom target audiences'],
    campaigns: ['Campaign Management', 'Plan and track campaigns with clearly labeled simulated sample data'],
    analytics: ['Campaign Analytics', 'Dynamic rate calculations and interactive performance visualizations'],
    reports: ['Reports Center', 'Generate downloadable CSV & Excel reports directly from SQLite'],
    compliance: ['Privacy & Compliance', 'Consent tracking, unsubscribe management, and audit logs'],
    settings: ['Settings', 'Administrator account profile, password update, and platform notes'],
  },
  loaders: {},
};

function escapeHtml(val) {
  if (val === null || val === undefined) return '';
  return String(val)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

function showLoading(show) {
  const bar = document.getElementById('loading-bar');
  if (bar) bar.classList.toggle('hidden', !show);
}

function toast(message, type = 'info') {
  const container = document.getElementById('toast-container');
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  el.textContent = message;
  container.appendChild(el);
  setTimeout(() => {
    el.style.opacity = '0';
    setTimeout(() => el.remove(), 250);
  }, 3800);
}

async function apiFetch(url, options = {}) {
  const headers = { ...(options.headers || {}) };
  const method = (options.method || 'GET').toUpperCase();
  const isFormData = options.body instanceof FormData;

  if (!isFormData && options.body && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }
  if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(method) && App.csrfToken) {
    headers['X-CSRF-Token'] = App.csrfToken;
  }

  const res = await fetch(url, { ...options, method, headers, credentials: 'same-origin' });
  if (res.status === 401 && !url.includes('/api/auth/')) {
    window.location.href = '/login';
    throw new Error('Session expired. Redirecting to login.');
  }

  const contentType = res.headers.get('content-type') || '';
  const payload = contentType.includes('application/json') ? await res.json() : await res.text();
  if (!res.ok) {
    throw new Error((payload && payload.error) || `Request failed (${res.status})`);
  }
  return payload;
}

function destroyChart(key) {
  if (App.charts[key]) {
    App.charts[key].destroy();
    delete App.charts[key];
  }
}

function openModal({ title, bodyHtml, footerHtml = '', wide = false, onOpen = null }) {
  const overlay = document.getElementById('modal-overlay');
  const box = document.getElementById('modal-box');
  document.getElementById('modal-title').textContent = title;
  document.getElementById('modal-body').innerHTML = bodyHtml;
  document.getElementById('modal-footer').innerHTML = footerHtml;
  box.classList.toggle('wide', wide);
  overlay.classList.remove('hidden');
  if (onOpen) onOpen();
}

function closeModal() {
  document.getElementById('modal-overlay').classList.add('hidden');
}

function confirmDialog(title, message, onConfirm, confirmLabel = 'Confirm', danger = true) {
  openModal({
    title,
    bodyHtml: `<p>${escapeHtml(message)}</p>`,
    footerHtml: `
      <button class="btn btn-secondary" id="confirm-cancel-btn">Cancel</button>
      <button class="btn ${danger ? 'btn-danger' : 'btn-primary'}" id="confirm-ok-btn">${escapeHtml(confirmLabel)}</button>
    `,
    onOpen: () => {
      document.getElementById('confirm-cancel-btn').onclick = closeModal;
      document.getElementById('confirm-ok-btn').onclick = async () => {
        closeModal();
        await onConfirm();
      };
    },
  });
}

function renderSettingsProfile() {
  const container = document.getElementById('settings-profile');
  if (!container || !App.user) return;
  container.innerHTML = `
    <div class="detail-item"><label>Username</label><span>${escapeHtml(App.user.username)}</span></div>
    <div class="detail-item"><label>Full Name</label><span>${escapeHtml(App.user.full_name)}</span></div>
    <div class="detail-item"><label>Email</label><span>${escapeHtml(App.user.email)}</span></div>
    <div class="detail-item"><label>Role</label><span class="badge badge-info">${escapeHtml(App.user.role)}</span></div>
    <div class="detail-item"><label>Created</label><span>${escapeHtml(App.user.created_at || 'N/A')}</span></div>
  `;
}

async function navigateTo(view) {
  if (!App.viewMeta[view]) view = 'dashboard';
  App.currentView = view;
  window.location.hash = view;

  document.querySelectorAll('.nav-item').forEach((el) => {
    el.classList.toggle('active', el.dataset.view === view);
  });
  document.querySelectorAll('.view').forEach((el) => {
    el.classList.toggle('active', el.id === `view-${view}`);
  });

  const [title, subtitle] = App.viewMeta[view];
  document.getElementById('page-title').textContent = title;
  document.getElementById('page-subtitle').textContent = subtitle;

  // Close mobile sidebar
  document.getElementById('sidebar').classList.remove('mobile-open');
  document.getElementById('sidebar-backdrop').classList.add('hidden');

  if (view === 'settings') {
    renderSettingsProfile();
    return;
  }
  if (typeof App.loaders[view] === 'function') {
    showLoading(true);
    try {
      await App.loaders[view]();
    } catch (err) {
      toast(err.message || 'Failed to load view.', 'error');
    } finally {
      showLoading(false);
    }
  }
}

async function bootstrap() {
  try {
    const me = await apiFetch('/api/auth/me');
    App.csrfToken = me.csrf_token;
    App.user = me.user;
    document.getElementById('sidebar-user-name').textContent = me.user.full_name || me.user.username;
    document.getElementById('sidebar-user-role').textContent = me.user.role || 'admin';
    document.getElementById('user-avatar').textContent = (me.user.full_name || me.user.username || 'A')[0].toUpperCase();
  } catch (err) {
    window.location.href = '/login';
    return;
  }

  // Sidebar navigation
  document.querySelectorAll('.nav-item').forEach((link) => {
    link.addEventListener('click', (e) => {
      e.preventDefault();
      navigateTo(link.dataset.view);
    });
  });

  // Sidebar collapse & mobile drawer
  const sidebar = document.getElementById('sidebar');
  const backdrop = document.getElementById('sidebar-backdrop');
  document.getElementById('sidebar-collapse-btn').addEventListener('click', () => {
    sidebar.classList.toggle('collapsed');
  });
  document.getElementById('mobile-menu-btn').addEventListener('click', () => {
    sidebar.classList.add('mobile-open');
    backdrop.classList.remove('hidden');
  });
  backdrop.addEventListener('click', () => {
    sidebar.classList.remove('mobile-open');
    backdrop.classList.add('hidden');
  });

  // Refresh button
  document.getElementById('refresh-current-btn').addEventListener('click', () => navigateTo(App.currentView));

  // Modal close
  document.getElementById('modal-close-btn').addEventListener('click', closeModal);
  document.getElementById('modal-overlay').addEventListener('click', (e) => {
    if (e.target.id === 'modal-overlay') closeModal();
  });

  // Logout
  document.getElementById('logout-btn').addEventListener('click', async () => {
    try {
      await apiFetch('/api/auth/logout', { method: 'POST' });
    } finally {
      window.location.href = '/login';
    }
  });

  // Settings password change
  document.getElementById('change-password-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const curPw = document.getElementById('cur-password').value;
    const newPw = document.getElementById('new-password').value;
    const confPw = document.getElementById('confirm-password').value;
    if (newPw !== confPw) {
      toast('New password and confirmation do not match.', 'error');
      return;
    }
    try {
      const res = await apiFetch('/api/auth/change-password', {
        method: 'POST',
        body: JSON.stringify({ current_password: curPw, new_password: newPw }),
      });
      toast(res.message, 'success');
      e.target.reset();
    } catch (err) {
      toast(err.message, 'error');
    }
  });

  // Initial view from hash
  const initialHash = (window.location.hash || '#dashboard').replace('#', '');
  await navigateTo(App.viewMeta[initialHash] ? initialHash : 'dashboard');
}

document.addEventListener('DOMContentLoaded', bootstrap);
