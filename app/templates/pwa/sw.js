/* Service worker de Control GM.
   Regla de oro: NUNCA guarda páginas ni datos financieros (ni respuestas con sesión).
   - /static/ (css, js, íconos): red primero; si no hay red, copia guardada.
   - Navegaciones: siempre la red; si falla, la página local «sin conexión» (precargada).
   - Todo lo demás (formularios, APIs, páginas con datos): ni se toca. */
const CACHE = 'finanzas-{{ version }}';
const SIN_CONEXION = '{{ pagina_sin_conexion }}';

self.addEventListener('install', (evento) => {
  evento.waitUntil(caches.open(CACHE).then((cache) => cache.add(SIN_CONEXION)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (evento) => {
  evento.waitUntil(
    caches.keys().then((nombres) => Promise.all(nombres.filter((n) => n.startsWith('finanzas-') && n !== CACHE).map((n) => caches.delete(n))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (evento) => {
  const peticion = evento.request;
  if (peticion.method !== 'GET') return;
  const url = new URL(peticion.url);
  if (url.origin !== self.location.origin) return;

  if (peticion.mode === 'navigate') {
    evento.respondWith(fetch(peticion).catch(() => caches.match(SIN_CONEXION)));
    return;
  }
  if (url.pathname.startsWith('/static/')) {
    evento.respondWith(
      fetch(peticion).then((respuesta) => {
        if (respuesta.ok) { const copia = respuesta.clone(); caches.open(CACHE).then((cache) => cache.put(peticion, copia)); }
        return respuesta;
      }).catch(() => caches.match(peticion))
    );
  }
});
