/* Categoría principal + subcategoría: la subcategoría solo ofrece las de la categoría elegida (y se oculta si no tiene). */
(function () {
  'use strict';

  function ajustar(caja, tipo) {
    var principal = caja.querySelector('[data-principal]');
    var sub = caja.querySelector('[data-sub]');
    var cajaSub = caja.querySelector('[data-caja-sub]');
    caja.dataset.tipo = tipo || '';
    var primera = null;
    Array.prototype.forEach.call(principal.options, function (op) {
      var coincide = !tipo || op.dataset.tipo === tipo;
      op.hidden = !coincide;
      op.disabled = !coincide;
      if (coincide && !primera) primera = op;
    });
    var actual = principal.options[principal.selectedIndex];
    if (!actual || actual.disabled) principal.value = primera ? primera.value : '';
    var visibles = 0, primeraSub = null;
    Array.prototype.forEach.call(sub.options, function (op) {
      var coincide = op.dataset.padre === principal.value;
      op.hidden = !coincide;
      op.disabled = !coincide;
      if (coincide) { visibles++; if (!primeraSub) primeraSub = op; }
    });
    var actualSub = sub.options[sub.selectedIndex];
    if (!actualSub || actualSub.disabled) sub.value = primeraSub ? primeraSub.value : '';
    cajaSub.hidden = visibles <= 1;
  }

  document.addEventListener('change', function (e) {
    if (!e.target.matches || !e.target.matches('[data-principal]')) return;
    var caja = e.target.closest('[data-selector-categoria]');
    ajustar(caja, caja.dataset.tipo);
  });

  window.ajustarCategoria = ajustar;
  document.querySelectorAll('[data-selector-categoria]').forEach(function (caja) {
    if (!caja.closest('#form-movimiento')) ajustar(caja, '');
  });
})();
