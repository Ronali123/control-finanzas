/* Dashboard: gasto acumulado del mes vs mes anterior vs ritmo ideal (Chart.js local; colores desde tokens.css) */
(function () {
  'use strict';
  var lienzo = document.getElementById('grafico-acumulado');
  var datosEl = document.getElementById('datos-acumulado');
  if (!lienzo || !datosEl || typeof Chart === 'undefined') return;

  var d = JSON.parse(datosEl.textContent);
  var formato = new Intl.NumberFormat('es-CL');
  var clp = function (n) { return '$' + formato.format(n); };
  var grafico = null;
  var dias = [];
  for (var i = 1; i <= d.dias; i++) dias.push(i);

  function dibujar() {
    if (grafico) grafico.destroy();
    var suave = window.colorDe('--tinta-suave'), rejilla = window.colorDe('--borde');
    var series = [
      { label: 'Este mes', data: d.actual, borderColor: window.colorDe('--acento-tinta'), borderWidth: 4, pointRadius: 0, tension: 0.15 },
      { label: 'Mes anterior', data: d.anterior, borderColor: suave, borderWidth: 2, borderDash: [8, 5], pointRadius: 0, tension: 0.15 }
    ];
    if (d.ideal.length) series.push({ label: 'Ritmo ideal', data: d.ideal, borderColor: window.colorDe('--aviso'), borderWidth: 2, borderDash: [2, 5], pointRadius: 0 });
    grafico = new Chart(lienzo, {
      type: 'line',
      data: { labels: dias, datasets: series },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false,
        interaction: { mode: 'index', intersect: false },
        scales: {
          x: { grid: { display: false }, border: { color: rejilla }, ticks: { color: suave, maxTicksLimit: 8, autoSkip: true } },
          y: { beginAtZero: true, grid: { color: rejilla }, border: { display: false },
               ticks: { color: suave, maxTicksLimit: 5, callback: function (v) { return clp(v); } } }
        },
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: {
            title: function (items) { return 'Día ' + items[0].label; },
            label: function (c) { return ' ' + c.dataset.label + ': ' + clp(c.parsed.y); } } }
        }
      }
    });
  }
  dibujar();
  var tema = document.getElementById('alternar-tema');
  if (tema) tema.addEventListener('click', function () { setTimeout(dibujar, 60); });
})();
