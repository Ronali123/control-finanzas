/* Pantalla de tarjetas: los botones del formulario de pago rellenan el monto */
(function () {
  'use strict';
  function formato(n) { return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, '.'); }

  document.querySelectorAll('form[data-pago]').forEach(function (form) {
    var monto = form.querySelector('[data-monto]');
    if (!monto) return;

    function llenar(clave) {
      var valor = parseInt(form.dataset[clave] || '0', 10);
      monto.value = valor > 0 ? formato(valor) : '';
    }
    form.querySelectorAll('[data-llenar]').forEach(function (boton) {
      boton.addEventListener('click', function () { llenar(boton.dataset.llenar); });
    });
    llenar('pendiente');
  });
})();
