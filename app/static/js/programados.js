/* Gastos programados: el botón «Pagar» abre la confirmación dentro de la fila (una a la vez), con los datos de esa fila */
(function () {
  'use strict';
  var plantilla = document.getElementById('plantilla-pago');
  if (!plantilla) return;
  var abierta = null;   // { fila, boton }

  function cerrar() {
    if (!abierta) return;
    abierta.fila.remove();
    abierta.boton.setAttribute('aria-expanded', 'false');
    abierta = null;
  }

  function abrir(boton) {
    var anterior = abierta && abierta.boton;
    cerrar();
    if (anterior === boton) return;   // segundo clic en el mismo botón: se cierra
    var form = plantilla.content.firstElementChild.cloneNode(true);
    form.action = boton.dataset.url;
    form.querySelector('.pago-titulo').textContent = 'Confirmar pago · ' + boton.dataset.nombre;
    form.querySelector('[data-detalle]').textContent = 'Estimado: ' + boton.dataset.estimado + '. Si pagas otro monto verás la diferencia.';
    var monto = form.querySelector('[data-campo="monto"]'), medio = form.querySelector('[data-campo="medio"]');
    var ayuda = form.querySelector('[data-ayuda-tarjeta]');
    monto.value = boton.dataset.monto;
    if (boton.dataset.medio) medio.value = boton.dataset.medio;
    function mostrarAyuda() { ayuda.hidden = medio.value.indexOf('t:') !== 0; }
    medio.addEventListener('change', mostrarAyuda);
    mostrarAyuda();
    form.querySelector('[data-cancelar]').addEventListener('click', cerrar);

    var filaBoton = boton.closest('tr');
    var fila = document.createElement('tr');
    fila.className = 'fila-pago';
    var celda = document.createElement('td');
    celda.colSpan = filaBoton.children.length;
    celda.className = 'ap-ancho';
    celda.appendChild(form);
    fila.appendChild(celda);
    filaBoton.after(fila);
    boton.setAttribute('aria-expanded', 'true');
    abierta = { fila: fila, boton: boton };
    monto.focus();
    monto.select();
  }

  document.querySelectorAll('[data-pagar]').forEach(function (boton) {
    boton.addEventListener('click', function () { abrir(boton); });
  });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') cerrar(); });
})();
