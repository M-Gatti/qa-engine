const perfil = sessionStorage.getItem('perfil');
if (!sessionStorage.getItem('token') || !perfil) location.replace('/login.html');
document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('[data-perfil]').forEach((el) => (el.textContent = perfil));
  document.querySelectorAll('[data-so]').forEach((el) => { if (el.dataset.so !== perfil) el.remove(); });
});
