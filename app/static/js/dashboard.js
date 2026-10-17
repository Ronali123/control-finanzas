/* Dashboard: torta de gasto por categoría (Chart.js local) */
(function () {
  'use strict';
  var lienzo = document.getElementById('grafico-categorias');
  var datosEl = document.getElementById('datos-categorias');
  if (!lienzo || !datosEl || typeof Chart === 'undefined') return;

  var datos = JSON.parse(datosEl.textContent);
  var estilos = getComputedStyle(document.documentElement);
  var borde = estilos.getPropertyValue('--superficie').trim() || '#fff';
  var formato = new Intl.NumberFormat('es-CL');

  new Chart(lienzo, {
    type: 'doughnut',
    data: {
      labels: datos.map(function (d) { return d.nombre; }),
      datasets: [{
        data: datos.map(function (d) { return d.total; }),
        backgroundColor: datos.map(function (d) { return d.color; }),
        borderColor: borde,
        borderWidth: 2
      }]
    },
    options: {
      responsive: true,
      animation: false,
      maintainAspectRatio: false,
      cutout: '62%',
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { label: function (c) { return ' ' + c.label + ': $' + formato.format(c.parsed); } } }
      }
    }
  });
})();
