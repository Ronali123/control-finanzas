/* Selector de emojis para el campo de ícono de las categorías (sin librerías externas). */
(function () {
  'use strict';

  var GRUPOS = [
    ['Comida', '🛒 🥩 🥓 🥚 🥕 🥦 🍎 🍌 🍇 🍞 🧀 🥛 🐟 🍗 🍝 🍕 🍔 🌮 🍣 🥗 🍰 🍫 🍿 🍦 ☕ 🍺 🍷 🥤 🧃'.split(' ')],
    ['Hogar y cuentas', '🏠 🛋️ 🛏️ 🚿 🧹 🧺 🔧 🔨 💡 🔌 🚰 🔥 🌐 📱 💻 📺 📞 🗑️ 🪴 🧾'.split(' ')],
    ['Transporte', '🚗 ⛽ 🅿️ 🛣️ 🚌 🚇 🚕 🏍️ 🚲 ✈️ 🚢 🛞 🔩'.split(' ')],
    ['Salud y cuidado', '🩺 💊 🦷 👓 💇 💅 🧴 🏥 🧘 🩹'.split(' ')],
    ['Ocio y deporte', '🎬 🎮 🎵 🎧 📚 🎨 🎁 🎉 🏊 ⚽ 🏋️ 🚴 🏖️ 🎟️ 🧩'.split(' ')],
    ['Personas y mascotas', '👕 👟 👶 🎓 🏫 ✏️ 🐶 🐱 🐾 🧸 💍 👨‍👩‍👧'.split(' ')],
    ['Dinero', '💼 💰 💵 💳 🏦 📈 📉 🪙 🏷️ ➕ ➖ 🔁 🧮 🧾 ⭐ ❤️ ❓ 📦'.split(' ')]
  ];

  function construir(panel, campo) {
    GRUPOS.forEach(function (grupo) {
      var titulo = document.createElement('h4');
      titulo.textContent = grupo[0];
      var caja = document.createElement('div');
      caja.className = 'emojis';
      grupo[1].forEach(function (e) {
        var b = document.createElement('button');
        b.type = 'button';
        b.textContent = e;
        b.setAttribute('aria-label', 'Usar ' + e);
        b.addEventListener('click', function () {
          campo.value = e;
          campo.dispatchEvent(new Event('input', { bubbles: true }));
          panel.hidden = true;
          var abrir = panel.parentNode.querySelector('[data-emoji-abrir]');
          if (abrir) abrir.setAttribute('aria-expanded', 'false');
        });
        caja.appendChild(b);
      });
      panel.appendChild(titulo);
      panel.appendChild(caja);
    });
  }

  document.addEventListener('click', function (e) {
    var abrir = e.target.closest && e.target.closest('[data-emoji-abrir]');
    if (!abrir) return;
    var caja = abrir.closest('[data-emoji]');
    var panel = caja.querySelector('[data-emoji-panel]');
    if (!panel.firstChild) construir(panel, caja.querySelector('input'));
    panel.hidden = !panel.hidden;
    abrir.setAttribute('aria-expanded', String(!panel.hidden));
  });
})();
