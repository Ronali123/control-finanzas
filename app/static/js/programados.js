/* Gastos programados: modal de confirmación de pago (uno solo, se llena con los datos de la fila elegida) */
(function () {
  'use strict';
  var dialogo = document.getElementById('dialogo-pago');
  if (!dialogo) return;
  var form = document.getElementById('form-pago');
  var monto = document.getElementById('pago-monto');
  var medio = document.getElementById('pago-medio');
  var ayudaTarjeta = document.getElementById('pago-ayuda-tarjeta');
  function mostrarAyuda() { ayudaTarjeta.hidden = medio.value.indexOf('t:') !== 0; }
  medio.addEventListener('change', mostrarAyuda);

  document.querySelectorAll('[data-pagar]').forEach(function (boton) {
    boton.addEventListener('click', function () {
      form.action = boton.dataset.url;
      document.getElementById('titulo-pago').textContent = 'Confirmar pago: ' + boton.dataset.nombre;
      document.getElementById('pago-detalle').textContent = 'Monto estimado ' + boton.dataset.estimado + '. Escribe el monto real si fue distinto.';
      monto.value = boton.dataset.monto;
      if (boton.dataset.medio) medio.value = boton.dataset.medio;
      mostrarAyuda();
      dialogo.showModal();
      monto.focus();
      monto.select();
    });
  });

  document.getElementById('pago-cancelar').addEventListener('click', function () { dialogo.close(); });
  // clic en el fondo oscuro (fuera de la caja) cierra el modal; Esc también lo cierra
  dialogo.addEventListener('click', function (e) {
    var r = dialogo.getBoundingClientRect();
    var fuera = e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    if (fuera) dialogo.close();
  });
})();
