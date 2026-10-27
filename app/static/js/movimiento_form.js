/* Formulario de movimiento: muestra solo los campos que corresponden al tipo elegido */
(function () {
  'use strict';
  var form = document.getElementById('form-movimiento');
  if (!form) return;

  var radios = form.querySelectorAll('input[type="radio"][name="tipo"]');
  var tipoOculto = form.querySelector('input[type="hidden"][name="tipo"]');
  var cajaCategoria = form.querySelector('[data-selector-categoria]');
  var etiquetaCuenta = form.querySelector('[data-etiqueta-cuenta]');

  function tipoActual() {
    if (tipoOculto) return tipoOculto.value;
    var marcado = form.querySelector('input[name="tipo"]:checked');
    return marcado ? marcado.value : 'gasto';
  }

  function actualizar() {
    var tipo = tipoActual();
    form.querySelectorAll('[data-solo]').forEach(function (el) {
      var visible = el.dataset.solo.split(' ').indexOf(tipo) !== -1;
      el.hidden = !visible;
      el.querySelectorAll('select, input').forEach(function (campo) { campo.disabled = !visible; });
    });
    if (cajaCategoria && window.ajustarCategoria) window.ajustarCategoria(cajaCategoria, tipo);
    // al mostrar/ocultar bloques se reactivaron todos sus campos: reaplica «Pagar con»
    if (window.aplicarMedioPago) {
      form.querySelectorAll('[data-medio-pago]').forEach(function (caja) { window.aplicarMedioPago(caja); });
    }
    if (etiquetaCuenta) {
      etiquetaCuenta.textContent = tipo === 'transferencia' ? 'Cuenta de origen *' : 'Cuenta *';
    }
  }

  radios.forEach(function (r) { r.addEventListener('change', actualizar); });
  actualizar();
})();
