/* Shared UI behaviour for every page: flash toasts, auth tabs, password toggle,
   form loading state, confirm dialogs, copy buttons. No data lives here. */
(function () {
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];

  // Flask flash() messages -> toasts
  const box = document.getElementById('toasts');
  (window.SELA_FLASH || []).forEach(([cat, msg]) => {
    const el = document.createElement('div');
    el.className = 'sela-toast ' + cat;
    el.textContent = msg;
    box.appendChild(el);
    setTimeout(() => el.remove(), 6000);
  });

  // Login / register tabs
  const tabs = $$('[data-auth-tab]');
  if (tabs.length) {
    const titles = { login: 'Selamat datang kembali', register: 'Buat akun baru' };
    const set = (name) => {
      tabs.forEach(t => t.classList.toggle('on', t.dataset.authTab === name));
      $$('[data-auth-pane]').forEach(f => { f.hidden = f.dataset.authPane !== name; });
      document.getElementById('authTitle').textContent = titles[name];
    };
    tabs.forEach(t => t.addEventListener('click', () => set(t.dataset.authTab)));
    // After a failed register the server re-renders "/"; keep the register tab if the user was on it
    if (sessionStorage.getItem('sela:auth') === 'register') set('register');
    tabs.forEach(t => t.addEventListener('click', () => sessionStorage.setItem('sela:auth', t.dataset.authTab)));
  }

  // Show / hide password
  $$('[data-toggle-pw]').forEach(b => b.addEventListener('click', () => {
    const i = b.parentElement.querySelector('input');
    i.type = i.type === 'password' ? 'text' : 'password';
    b.textContent = i.type === 'password' ? 'Lihat' : 'Sembunyi';
  }));

  // Client-side confirm-password check (the backend only stores username + password)
  $$('form[data-check-confirm]').forEach(f => f.addEventListener('submit', e => {
    const pw = f.querySelector('input[name=password]').value;
    const cf = f.querySelector('[data-confirm-field]').value;
    if (pw !== cf) {
      e.preventDefault();
      f.querySelector('[data-form-error]').textContent = 'Konfirmasi kata sandi tidak cocok.';
    }
  }));

  // Confirm dialogs (same behaviour as the old templates)
  $$('form[data-confirm]').forEach(f => f.addEventListener('submit', e => {
    if (!confirm(f.dataset.confirm)) e.preventDefault();
  }));

  // Loading state on submit buttons
  $$('form[data-loading]').forEach(f => f.addEventListener('submit', e => {
    if (e.defaultPrevented) return;
    const btn = f.querySelector('button[type=submit]');
    if (btn) { const label = f.dataset.loading; setTimeout(() => { btn.disabled = true; btn.innerHTML = '<span class="spin"></span>' + label; }, 0); }
  }));

  // Copy buttons
  $$('[data-copy]').forEach(b => b.addEventListener('click', () => {
    navigator.clipboard.writeText(b.dataset.copy);
    const old = b.textContent; b.textContent = 'Tersalin ✓'; setTimeout(() => { b.textContent = old; }, 1600);
  }));
})();
