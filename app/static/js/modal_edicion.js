/* Editar en una ventana (modal): los enlaces con data-modal abren su página dentro de un diálogo.
   La página se carga en un iframe; al guardar (o cancelar) la página resultante ya no es un formulario
   de edición, así que se recarga la pantalla de fondo conservando los avisos. */
(function () {
  'use strict';
  var CLAVE_AVISOS = 'avisosModal';

  // avisos que quedaron pendientes del guardado hecho en la ventana
  try {
    var pendientes = sessionStorage.getItem(CLAVE_AVISOS);
    if (pendientes) {
      sessionStorage.removeItem(CLAVE_AVISOS);
      var principal = document.querySelector('main.contenedor');
      if (principal) principal.insertAdjacentHTML('afterbegin', pendientes);
    }
  } catch (e) { /* sin sessionStorage: solo se pierde el aviso */ }

  var dialogo, marco;

  function crear() {
    dialogo = document.createElement('dialog');
    dialogo.className = 'dialogo-edicion';
    dialogo.setAttribute('aria-label', 'Editar');
    dialogo.innerHTML = '<button type="button" class="cerrar-dialogo" aria-label="Cerrar">✕</button><iframe title="Editar"></iframe>';
    document.body.appendChild(dialogo);
    marco = dialogo.querySelector('iframe');
    dialogo.querySelector('.cerrar-dialogo').addEventListener('click', function () { dialogo.close(); });
    dialogo.addEventListener('click', function (e) { if (e.target === dialogo && e.detail !== 0) dialogo.close(); });
    dialogo.addEventListener('close', function () { marco.src = 'about:blank'; });
    marco.addEventListener('load', alCargar);
  }

  function ajustarAlto() {
    try {
      var alto = marco.contentDocument.documentElement.scrollHeight;
      marco.style.height = Math.min(alto + 2, Math.round(window.innerHeight * 0.82)) + 'px';
    } catch (e) { /* mismo origen: no debería fallar */ }
  }

  function alCargar() {
    var ventana = marco.contentWindow, doc;
    try { doc = marco.contentDocument; } catch (e) { return; }
    if (!doc || ventana.location.href === 'about:blank') return;
    if (doc.body.dataset.edicion === undefined) {
      // ya no es un formulario de edición: se guardó (o se canceló). Recarga la pantalla de fondo.
      try {
        var avisos = Array.prototype.map.call(doc.querySelectorAll('main .aviso'), function (a) { return a.outerHTML; }).join('');
        if (avisos) sessionStorage.setItem(CLAVE_AVISOS, avisos);
      } catch (e) { /* ignora */ }
      var destino = ventana.location.href;
      if (destino === window.location.href) window.location.reload(); else window.location.assign(destino);
      return;
    }
    ajustarAlto();
    if (window.ResizeObserver) new ResizeObserver(ajustarAlto).observe(doc.body);
    var primero = doc.querySelector('form input:not([type=hidden]):not([type=color]), form select');
    if (primero) primero.focus();
  }

  document.addEventListener('click', function (e) {
    var enlace = e.target.closest && e.target.closest('a[data-modal]');
    if (!enlace || e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return;
    e.preventDefault();
    if (!dialogo) crear();
    marco.style.height = '200px';
    marco.src = enlace.href;
    dialogo.showModal();
  });
})();
