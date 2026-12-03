// Se importa dentro del service worker generado (vite.config.js > workbox.importScripts).
// Cuando una version nueva de la app reemplaza a una anterior, recarga las pestanas abiertas para que nadie
// se quede viendo la copia vieja guardada en cache. En la primera visita (sin version anterior) no recarga nada.
// La recarga NO va dentro de waitUntil: la pagina recargada necesita al service worker ya activo; si la
// activacion esperara a la recarga, ambas se esperarian para siempre.
let esActualizacion = false
self.addEventListener('install', () => { esActualizacion = !!self.registration.active })
self.addEventListener('activate', (event) => {
  if (!esActualizacion) return
  const tomado = self.clients.claim()
  event.waitUntil(tomado)
  tomado
    .then(() => self.clients.matchAll({ type: 'window' }))
    .then((ventanas) => ventanas.forEach((v) => { if ('navigate' in v) v.navigate(v.url).catch(() => {}) }))
})
