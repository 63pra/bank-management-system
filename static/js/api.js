const api = {
  async request(method, url, body) {
    const opts = { method, headers: { 'Content-Type': 'application/json' } };
    if (body !== undefined) opts.body = JSON.stringify(body);
    const res = await fetch(url, opts);

    if (res.status === 401 && !url.endsWith('/auth/login')) {
      window.location = '/login';
      throw new Error('Session expired');
    }
    let json = null;
    try { json = await res.json(); } catch (_) { const money = (v) => '₹' + Number(v || 0).toLocaleString('en-IN', {
  minimumFractionDigits: 2, maximumFractionDigits: 2 });

const compact = (v) => {
  const n = Number(v || 0);
  if (n >= 1e7) return '₹' + (n / 1e7).toFixed(2) + ' Cr';
  if (n >= 1e5) return '₹' + (n / 1e5).toFixed(2) + ' L';
  return money(n);
};

const dt = (v) => v ? new Date(v).toLocaleString('en-IN',
  { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—';
const d  = (v) => v ? new Date(v).toLocaleDateString('en-IN',
  { day: '2-digit', month: 'short', year: 'numeric' }) : '—';

const esc = (s) => String(s ?? '').replace(/[&<>"']/g,
  (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

const badge = (status) => {
  const map = { ACTIVE: 'success', VERIFIED: 'success', SUCCESS: 'success',
                PENDING: 'warning', DORMANT: 'secondary', INACTIVE: 'secondary',
                FROZEN: 'info', CLOSED: 'dark', REJECTED: 'danger', FAILED: 'danger' };
  return `<span class="badge text-bg-${map[status] || 'secondary'}">${esc(status)}</span>`;
};

function toast(message, kind = 'success') {
  const el = document.createElement('div');
  el.className = `toast align-items-center text-bg-${kind} border-0 show`;
  el.innerHTML = `<div class="d-flex"><div class="toast-body">${esc(message)}</div>
    <button class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button></div>`;
  document.getElementById('toasts').appendChild(el);
  setTimeout(() => el.remove(), 5000);
}

async function logout() {
  await api.post('/api/auth/logout');
  window.location = '/login';
}

document.addEventListener('DOMContentLoaded', async () => {
  const who = document.getElementById('whoami');
  if (!who) return;
  try {
    const me = await api.get('/api/auth/me');
    who.textContent = `${me.data.full_name} · ${me.data.role}`;
  } catch (_) {  }
});
