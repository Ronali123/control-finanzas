/* «Mes que afecta»: sigue a la fecha hasta que el usuario lo cambie a mano */
(function () {
  'use strict';
  document.querySelectorAll('input[type="month"][data-mes-afecta]').forEach(function (mes) {
    var form = mes.form;
    var fecha = form && form.querySelector('input[type="date"][name="fecha"]');
    if (!fecha) return;
    var manual = false;
    mes.addEventListener('input', function () { manual = true; });

    function esIngreso() {
      if (mes.dataset.mesAfecta === 'ingreso') return true;
      var tipo = form.querySelector('input[name="tipo"]:checked');
      return !!tipo && tipo.value === 'ingreso';
    }

    function sugerir() {
      if (manual || !fecha.value) return;
      var partes = fecha.value.split('-');
      var anio = parseInt(partes[0], 10), m = parseInt(partes[1], 10), dia = parseInt(partes[2], 10);
      if (esIngreso() && dia >= 20) { m += 1; if (m === 13) { m = 1; anio += 1; } }  // un sueldo de fin de mes paga el mes que viene
      mes.value = anio + '-' + (m < 10 ? '0' : '') + m;
    }

    fecha.addEventListener('change', sugerir);
    form.querySelectorAll('input[name="tipo"]').forEach(function (r) { r.addEventListener('change', sugerir); });
  });
})();
