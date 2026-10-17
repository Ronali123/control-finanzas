/* JavaScript común: tema, registro rápido, separador de miles y confirmaciones */
(function () {
  'use strict';

  // --- modo claro / oscuro (se guarda en el navegador) ---
  var boton = document.getElementById('alternar-tema');
  if (boton) {
    boton.addEventListener('click', function () {
      var raiz = document.documentElement;
      var oscuroActual = raiz.dataset.tema === 'oscuro' ||
        (!raiz.dataset.tema && window.matchMedia('(prefers-color-scheme: dark)').matches);
      var nuevo = oscuroActual ? 'claro' : 'oscuro';
      raiz.dataset.tema = nuevo;
      try { localStorage.setItem('tema', nuevo); } catch (e) {}
    });
  }

  // --- registro rápido: botón flotante + diálogo ---
  var dialogo = document.getElementById('dialogo-rapido');
  var abrir = document.getElementById('abrir-rapido');
  if (dialogo && abrir) {
    abrir.addEventListener('click', function () {
      dialogo.showModal();
      var monto = document.getElementById('rapido-monto');
      if (monto) monto.focus();
    });
    document.getElementById('cerrar-rapido').addEventListener('click', function () { dialogo.close(); });
    dialogo.addEventListener('click', function (e) { if (e.target === dialogo) dialogo.close(); });
  }

  // --- separador de miles mientras se escribe (el servidor también acepta números sin formato) ---
  function formatearMiles(input) {
    var digitos = input.value.replace(/\D/g, '');
    input.value = digitos ? digitos.replace(/\B(?=(\d{3})+(?!\d))/g, '.') : '';
  }
  document.querySelectorAll('input[data-miles]').forEach(function (input) {
    input.addEventListener('input', function () { formatearMiles(input); });
  });

  // --- confirmación antes de acciones destructivas ---
  document.querySelectorAll('form[data-confirmar]').forEach(function (form) {
    form.addEventListener('submit', function (e) {
      if (!window.confirm(form.dataset.confirmar)) e.preventDefault();
    });
  });

  // --- los avisos de éxito se ocultan solos ---
  document.querySelectorAll('.aviso.ok').forEach(function (aviso) {
    setTimeout(function () { aviso.style.display = 'none'; }, 6000);
  });
})();
