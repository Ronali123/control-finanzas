/* Dashboard: gasto del mes por categoría principal (barras horizontales, Chart.js local).
   Barra = gastado; la pista clara detrás = presupuesto (si lo hay). El detalle por subcategoría va en el tooltip. */
(function () {
  'use strict';
  var lienzo = document.getElementById('grafico-principales');
  var datosEl = document.getElementById('datos-principales');
  if (!lienzo || !datosEl || typeof Chart === 'undefined') return;

  var datos = JSON.parse(datosEl.textContent);
  var formato = new Intl.NumberFormat('es-CL');
  var clp = function (n) { return '$' + formato.format(n); };
  var hayPresupuesto = datos.some(function (d) { return d.presupuesto > 0; });
  var grafico = null;
  var movil = function () { return window.innerWidth < 600; };

  // en el celular los nombres largos se parten en varias líneas para que no se corten
  function partir(texto, ancho) {
    var lineas = [], actual = '';
    texto.split(' ').forEach(function (palabra) {
      if (actual && (actual + ' ' + palabra).length > ancho) { lineas.push(actual); actual = palabra; }
      else actual = actual ? actual + ' ' + palabra : palabra;
    });
    if (actual) lineas.push(actual);
    return lineas;
  }

  function variable(nombre, defecto) {
    return getComputedStyle(document.documentElement).getPropertyValue(nombre).trim() || defecto;
  }

  // valor al final de cada barra (etiqueta directa, sin tocar el eje)
  var etiquetasDeValor = {
    id: 'etiquetasDeValor',
    afterDatasetsDraw: function (chart) {
      var ctx = chart.ctx, meta = chart.getDatasetMeta(1);
      ctx.save();
      ctx.font = '600 12px system-ui, sans-serif';
      ctx.fillStyle = variable('--texto', '#18212d');
      ctx.textBaseline = 'middle';
      meta.data.forEach(function (barra, i) {
        var finPresupuesto = chart.scales.x.getPixelForValue(datos[i].presupuesto || 0);
        ctx.fillText(clp(datos[i].gastado), Math.max(barra.x, finPresupuesto) + 8, barra.y);
      });
      ctx.restore();
    }
  };

  function dibujar() {
    if (grafico) grafico.destroy();
    var suave = variable('--suave', '#5a6675'), borde = variable('--borde', '#dbe1e8');
    var datasets = [
      { label: 'Presupuesto', data: datos.map(function (d) { return d.presupuesto || null; }), grouped: false,
        backgroundColor: variable('--superficie-2', '#eef1f5'), borderColor: borde, borderWidth: 1,
        barPercentage: 0.9, categoryPercentage: 0.8, borderRadius: 4, hidden: !hayPresupuesto },
      { label: 'Gastado', data: datos.map(function (d) { return d.gastado; }), grouped: false,
        backgroundColor: variable('--primario', '#2457c5'), barPercentage: 0.5, categoryPercentage: 0.8, borderRadius: 4 }
    ];
    grafico = new Chart(lienzo, {
      type: 'bar',
      data: { labels: datos.map(function (d) { var t = d.icono + ' ' + d.nombre; return movil() ? partir(t, 15) : t; }), datasets: datasets },
      options: {
        indexAxis: 'y', responsive: true, maintainAspectRatio: false, animation: false,
        layout: { padding: { right: movil() ? 70 : 90 } },
        scales: {
          x: { beginAtZero: true, grid: { color: borde }, border: { display: false },
               ticks: { color: suave, callback: function (v) { return clp(v); }, maxTicksLimit: 5 } },
          y: { grid: { display: false }, border: { color: borde }, ticks: { color: variable('--texto', '#18212d'), font: { size: movil() ? 11 : 13 } } }
        },
        plugins: {
          legend: { display: hayPresupuesto, position: 'top', align: 'end', labels: { color: suave, boxWidth: 12, boxHeight: 12 } },
          tooltip: {
            filter: function (item) { return item.raw !== null; },
            callbacks: {
              label: function (c) {
                var d = datos[c.dataIndex];
                if (c.dataset.label === 'Presupuesto') return 'Presupuesto: ' + clp(d.presupuesto);
                var pct = d.presupuesto ? ' (' + Math.round(d.gastado * 100 / d.presupuesto) + '% del presupuesto)' : '';
                return 'Gastado: ' + clp(d.gastado) + pct;
              },
              afterBody: function (items) {
                var d = datos[items[0].dataIndex];
                return d.subs.map(function (s) { return '   ' + s.nombre + ': ' + clp(s.gastado); });
              }
            }
          }
        }
      },
      plugins: [etiquetasDeValor]
    });
  }

  // más alto por barra en el celular (los nombres ocupan 2 líneas)
  var caja = lienzo.parentElement;
  if (movil() && caja) caja.style.height = (70 + datos.length * 46) + 'px';
  dibujar();
  var tema = document.getElementById('alternar-tema');
  if (tema) tema.addEventListener('click', function () { setTimeout(dibujar, 60); });
})();
