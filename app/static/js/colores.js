/* Lee un token de color (tokens.css) ya resuelto para el tema activo, listo para Chart.js y <canvas>.
   Los tokens son light-dark()/color-mix(), que Chart.js no entiende: se resuelven con un elemento auxiliar. */
(function () {
  'use strict';
  var sonda = null;
  window.colorDe = function (token) {
    if (!sonda) {
      sonda = document.createElement('span');
      sonda.style.display = 'none';
      document.body.appendChild(sonda);
    }
    sonda.style.color = 'var(' + token + ')';
    return getComputedStyle(sonda).color;
  };
})();
