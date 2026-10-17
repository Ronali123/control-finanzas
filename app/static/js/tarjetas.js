/* Pantalla de tarjetas: el formulario de pago rellena el monto según el estado elegido */
(function () {
  'use strict';
  function formato(n) { return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, '.'); }

  document.querySelectorAll('form[data-pago]').forEach(function (form) {
    var estado = form.querySelector('[data-estado]');
    var monto = form.querySelector('[data-monto]');
    if (!estado || !monto) return;

    function llenar(clave) {
      var opcion = estado.selectedOptions[0];
      var valor = parseInt((opcion && opcion.dataset[clave]) || '0', 10);
      monto.value = valor > 0 ? formato(valor) : '';
    }
    form.querySelectorAll('[data-llenar]').forEach(function (boton) {
      boton.addEventListener('click', function () { llenar(boton.dataset.llenar); });
    });
    estado.addEventListener('change', function () { llenar('pendiente'); });
    llenar('pendiente');
  });
})();
