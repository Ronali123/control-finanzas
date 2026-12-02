/* Configuración → Tema: automático (sin valor guardado), claro u oscuro. Usa la misma clave «tema» de localStorage que el botón ◐. */
(function () {
  'use strict';
  var caja = document.querySelector('[data-tema-config]');
  if (!caja) return;
  var raiz = document.documentElement;
  var guardado = null;
  try { guardado = localStorage.getItem('tema'); } catch (e) {}
  var actual = guardado === 'claro' || guardado === 'oscuro' ? guardado : 'auto';
  caja.querySelectorAll('input[name="tema"]').forEach(function (radio) {
    radio.checked = radio.value === actual;
    radio.addEventListener('change', function () {
      try {
        if (radio.value === 'auto') localStorage.removeItem('tema'); else localStorage.setItem('tema', radio.value);
      } catch (e) {}
      if (radio.value === 'auto') delete raiz.dataset.tema; else raiz.dataset.tema = radio.value;
    });
  });
})();
