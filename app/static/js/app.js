/* JavaScript común: tema, registro rápido, separador de miles y confirmaciones */
(function () {
  'use strict';

  // --- menú lateral del celular ---
  (function () {
    var menu = document.getElementById('menu-principal'), abrir = document.getElementById('abrir-menu');
    var fondo = document.getElementById('fondo-menu'), cerrar = document.getElementById('cerrar-menu');
    if (!menu || !abrir) return;
    function mostrar(si) {
      menu.classList.toggle('abierto', si);
      document.body.classList.toggle('menu-abierto', si);
      fondo.hidden = !si;
      abrir.setAttribute('aria-expanded', si ? 'true' : 'false');
      if (si) cerrar.focus(); else abrir.focus();
    }
    abrir.addEventListener('click', function () { mostrar(true); });
    cerrar.addEventListener('click', function () { mostrar(false); });
    fondo.addEventListener('click', function () { mostrar(false); });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && menu.classList.contains('abierto')) mostrar(false); });
    window.matchMedia('(min-width: 761px)').addEventListener('change', function (e) { if (e.matches) { menu.classList.remove('abierto'); document.body.classList.remove('menu-abierto'); fondo.hidden = true; } });
  })();

  // --- modo claro / oscuro (se guarda en el navegador) ---
  var boton = document.getElementById('alternar-tema');
  if (boton) {
    boton.addEventListener('click', function () {
      var raiz = document.documentElement;
      var oscuroActual = raiz.dataset.tema === 'oscuro' ||
        (!raiz.dataset.tema && window.matchMedia('(prefers-color-scheme: dark)').matches);
      var nuevo = oscuroActual ? 'claro' : 'oscuro';
      raiz.dataset.tema = nuevo;
      try { localStorage.setItem('tema', nuevo); } catch (e) {}
    });
  }

  // --- registro rápido: botón flotante + diálogo ---
  var dialogo = document.getElementById('dialogo-rapido');
  var abridores = document.querySelectorAll('#abrir-rapido, [data-abrir-rapido]');
  if (dialogo && abridores.length) {
    abridores.forEach(function (abrir) {
      abrir.addEventListener('click', function () {
        dialogo.showModal();
        var monto = document.getElementById('rapido-monto');
        if (monto) monto.focus();
      });
    });
    document.getElementById('cerrar-rapido').addEventListener('click', function () { dialogo.close(); });
    // Se cierra solo al pulsar el fondo oscuro (el clic cae sobre el propio <dialog>, fuera de su caja).
    // Antes se comparaban coordenadas: un clic sin coordenadas (0,0), como el que generan algunos
    // navegadores al elegir una opción de una lista o al activar con el teclado, contaba como «fuera».
    var pulsoEnFondo = false;
    function fueraDeCaja(e) {
      var r = dialogo.getBoundingClientRect();
      return e.target === dialogo && e.detail !== 0 && (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom);
    }
    dialogo.addEventListener('mousedown', function (e) { pulsoEnFondo = fueraDeCaja({ target: e.target, detail: 1, clientX: e.clientX, clientY: e.clientY }); });
    dialogo.addEventListener('click', function (e) { if (pulsoEnFondo && fueraDeCaja(e)) dialogo.close(); pulsoEnFondo = false; });
  }

  // --- separador de miles mientras se escribe (el servidor también acepta números sin formato) ---
  function formatearMiles(input) {
    var digitos = input.value.replace(/\D/g, '');
    input.value = digitos ? digitos.replace(/\B(?=(\d{3})+(?!\d))/g, '.') : '';
  }
  // (delegado en el documento para que también funcione en campos que se crean después, p. ej. el pago dentro de la fila)
  document.addEventListener('input', function (e) {
    if (e.target.matches && e.target.matches('input[data-miles]')) formatearMiles(e.target);
  });

  // --- «Pagar con»: cuenta o tarjeta; contado o cuotas ---
  function formatoMiles(n) { return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, '.'); }

  function aplicarMedioPago(caja) {
    var elegido = caja.querySelector('input[name="medio"]:checked');
    var medio = elegido ? elegido.value : 'cuenta';
    var forma = caja.querySelector('input[name="forma"]:checked');
    forma = forma ? forma.value : 'contado';
    caja.querySelectorAll('[data-medio]').forEach(function (bloque) {
      var visible = bloque.dataset.medio === medio;
      bloque.hidden = !visible;
      bloque.querySelectorAll('select, input').forEach(function (c) { c.disabled = !visible; });
    });
    var cuotas = caja.querySelector('[data-cuotas]');
    if (cuotas) {
      var ver = medio === 'tarjeta' && forma === 'cuotas';
      cuotas.hidden = !ver;
      cuotas.querySelectorAll('input').forEach(function (c) { c.disabled = !ver; });
    }
  }
  window.aplicarMedioPago = aplicarMedioPago;

  function configurarCuotas(caja) {
    var form = caja.closest('form');
    if (!form) return;
    var monto = form.querySelector('[name="monto"]');
    var n = caja.querySelector('[name="cuotas"]');
    var valor = caja.querySelector('[name="valor_cuota"]');
    if (!monto || !n || !valor) return;
    function num(el) { return parseInt((el.value || '').replace(/\D/g, ''), 10) || 0; }
    function sugerir() {
      if (valor.dataset.manual !== '1') {
        var m = num(monto), c = num(n);
        valor.value = m && c ? formatoMiles(Math.round(m / c)) : '';
      }
    }
    valor.addEventListener('input', function () { valor.dataset.manual = '1'; });
    monto.addEventListener('input', sugerir);
    n.addEventListener('input', sugerir);
    if (!valor.value) sugerir();
  }

  document.querySelectorAll('[data-medio-pago]').forEach(function (caja) {
    caja.querySelectorAll('input[name="medio"], input[name="forma"]').forEach(function (radio) {
      radio.addEventListener('change', function () { aplicarMedioPago(caja); });
    });
    configurarCuotas(caja);
    aplicarMedioPago(caja);
  });

  // --- confirmación antes de acciones destructivas ---
  document.querySelectorAll('form[data-confirmar]').forEach(function (form) {
    form.addEventListener('submit', function (e) {
      if (!window.confirm(form.dataset.confirmar)) e.preventDefault();
    });
  });

  // --- los avisos de éxito se ocultan solos ---
  document.querySelectorAll('.aviso.ok').forEach(function (aviso) {
    setTimeout(function () { aviso.style.display = 'none'; }, 6000);
  });
})();
