/* Selector de emojis para el campo de ícono: todos los emojis de Unicode (static/data/emojis.json, generado de emoji-test.txt),
   en el orden oficial, con búsqueda por nombre (en inglés, como los publica Unicode). Sin servicios externos. */
(function () {
  'use strict';

  var origen = document.currentScript ? document.currentScript.src : '/static/js/selector_emoji.js';
  var cache = null;  // promesa con la lista [[emoji, nombre], ...]

  function cargar() {
    if (!cache) {
      var url = origen.replace(/js\/[^/]*$/, 'data/emojis.json');
      cache = fetch(url).then(function (r) { return r.json(); });
    }
    return cache;
  }

  function pintar(rejilla, lista, filtro) {
    var texto = filtro.trim().toLowerCase();
    var html = [];
    lista.forEach(function (par) {
      if (!texto || par[1].toLowerCase().indexOf(texto) !== -1) {
        html.push('<button type="button" data-e="' + par[0] + '" title="' + par[1] + '" aria-label="' + par[1] + '">' + par[0] + '</button>');
      }
    });
    rejilla.innerHTML = html.join('') || '<p class="vacio">Sin resultados. Prueba con el nombre en inglés (por ejemplo «car» o «fish»).</p>';
  }

  function abrir(caja) {
    var panel = caja.querySelector('[data-emoji-panel]');
    if (!panel.firstChild) {
      panel.innerHTML = '<input type="search" class="emoji-buscar" placeholder="Buscar (en inglés: car, fish, house…)" aria-label="Buscar emoji">' +
                        '<div class="emojis" data-emoji-rejilla>Cargando…</div>';
      var rejilla = panel.querySelector('[data-emoji-rejilla]');
      var buscar = panel.querySelector('.emoji-buscar');
      cargar().then(function (lista) {
        pintar(rejilla, lista, '');
        buscar.addEventListener('input', function () { pintar(rejilla, lista, buscar.value); });
      });
    }
    panel.hidden = !panel.hidden;
    caja.querySelector('[data-emoji-abrir]').setAttribute('aria-expanded', String(!panel.hidden));
    if (!panel.hidden) panel.querySelector('.emoji-buscar').focus();
  }

  document.addEventListener('click', function (e) {
    var destino = e.target.closest && e.target.closest('[data-emoji]');
    if (!destino) return;
    if (e.target.closest('[data-emoji-abrir]')) { abrir(destino); return; }
    var boton = e.target.closest('[data-e]');
    if (boton) {
      var campo = destino.querySelector('input[name]');
      campo.value = boton.dataset.e;
      campo.dispatchEvent(new Event('input', { bubbles: true }));
      destino.querySelector('[data-emoji-panel]').hidden = true;
      destino.querySelector('[data-emoji-abrir]').setAttribute('aria-expanded', 'false');
    }
  });

  // Enter dentro del buscador no debe enviar el formulario
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' && e.target.classList && e.target.classList.contains('emoji-buscar')) e.preventDefault();
  });
})();
