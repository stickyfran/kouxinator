// ═══════════════════════════════════════════════════════════════
// Koux Flexible PWA Service Worker
// Version: 3.0 — Offline-first + Background Sync + Push Notifications
// ═══════════════════════════════════════════════════════════════

const CACHE_NAME = 'koux-flexible-v3';
const API_CACHE = 'koux-flexible-api-v1';
const OFFLINE_URL = '/static/offline.html';

const PRECACHE = [
  '/static/css/output.css',
  '/static/fontawesome/css/all.min.css',
  '/static/fontawesome/webfonts/fa-solid-900.woff2',
  OFFLINE_URL,
];

// API paths for stale-while-revalidate caching
const API_PATHS = [
  '/ventas/api/stock-summary/',
  '/ventas/api/recent-orders/',
  '/ventas/api/woo-pending-count/',
  '/ventas/api/ml-pending-count/',
];

// ─── Install: precache static assets ─────────────────────────
self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then(cache => cache.addAll(PRECACHE))
      .then(() => self.skipWaiting())
  );
});

// ─── Activate: clean old caches ──────────────────────────────
self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys().then(keys =>
      Promise.all(
        keys.filter(k => k !== CACHE_NAME && k !== API_CACHE)
          .map(k => caches.delete(k))
      )
    ).then(() => self.clients.claim())
  );
});

// ═══════════════════════════════════════════════════════════════
// IndexedDB — Offline Sales Queue
// ═══════════════════════════════════════════════════════════════

function openQueue() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open('koux-flexible-offline', 1);
    req.onupgradeneeded = e => {
      const db = e.target.result;
      if (!db.objectStoreNames.contains('sales')) {
        db.createObjectStore('sales', { keyPath: 'id', autoIncrement: true });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

function addToQueue(data) {
  return openQueue().then(db => {
    return new Promise((resolve, reject) => {
      const tx = db.transaction('sales', 'readwrite');
      tx.objectStore('sales').add({ data, created: Date.now(), synced: false });
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
  });
}

function getPendingSales() {
  return openQueue().then(db => {
    return new Promise((resolve, reject) => {
      const tx = db.transaction('sales', 'readonly');
      const req = tx.objectStore('sales').getAll();
      req.onsuccess = () => resolve(req.result.filter(s => !s.synced));
      req.onerror = () => reject(req.error);
    });
  });
}

function markSynced(id) {
  return openQueue().then(db => {
    return new Promise((resolve, reject) => {
      const tx = db.transaction('sales', 'readwrite');
      const store = tx.objectStore('sales');
      const getReq = store.get(id);
      getReq.onsuccess = () => {
        const record = getReq.result;
        if (record) { record.synced = true; store.put(record); }
      };
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
  });
}

// ─── Background Sync: process pending offline sales ──────────
async function processPendingSales() {
  const sales = await getPendingSales();
  let synced = 0;

  for (const sale of sales) {
    try {
      const resp = await fetch('/ventas/api/offline-sale/', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(sale.data)
      });
      if (resp.ok) {
        await markSynced(sale.id);
        synced++;
      }
    } catch (e) {
      // Will retry on next sync
      console.warn('Offline sale sync failed, will retry:', e);
    }
  }

  // Notify all window clients
  const clients = await self.clients.matchAll({ type: 'window' });
  clients.forEach(client => {
    client.postMessage({
      type: 'sync-complete',
      count: synced,
      total: sales.length,
      pending: sales.length - synced
    });
  });
}

self.addEventListener('sync', event => {
  if (event.tag === 'offline-sales') {
    event.waitUntil(processPendingSales());
  }
});

// ═══════════════════════════════════════════════════════════════
// Fetch Event — Caching Strategies
// ═══════════════════════════════════════════════════════════════

self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  const isGet = event.request.method === 'GET';
  const pathname = url.pathname;

  // ── Offline sales interception (POST to venta-rapida) ──
  if (event.request.method === 'POST' && pathname.includes('/venta-rapida/')) {
    event.respondWith(
      fetch(event.request).catch(() => {
        return event.request.clone().formData().then(formData => {
          const data = {};
          for (const [key, value] of formData.entries()) {
            data[key] = value;
          }
          return addToQueue(data).then(() => {
            return new Response(JSON.stringify({
              ok: true,
              offline: true,
              msg: 'Venta guardada. Se sincronizará al restablecer la conexión.'
            }), {
              status: 202,
              headers: { 'Content-Type': 'application/json' }
            });
          });
        });
      })
    );
    return;
  }

  // Skip non-GET requests beyond this point
  if (!isGet) return;

  // ── API endpoints: stale-while-revalidate ──────────────
  if (API_PATHS.some(p => pathname.includes(p))) {
    event.respondWith(
      caches.open(API_CACHE).then(cache =>
        cache.match(event.request).then(cached => {
          const fetchPromise = fetch(event.request).then(networkResp => {
            if (networkResp && networkResp.status === 200) {
              cache.put(event.request, networkResp.clone());
            }
            return networkResp;
          }).catch(() => cached);
          return cached || fetchPromise;
        })
      )
    );
    return;
  }

  // ── Network-first for HTML / navigation requests ──────
  if (event.request.mode === 'navigate' || event.request.destination === 'document') {
    event.respondWith(
      fetch(event.request)
        .then(resp => {
          const clone = resp.clone();
          caches.open(CACHE_NAME).then(c => c.put(event.request, clone));
          return resp;
        })
        .catch(() =>
          caches.match(event.request).then(cached =>
            cached || caches.match(OFFLINE_URL)
          )
        )
    );
    return;
  }

  // ── Cache-first for static assets ─────────────────────
  if (event.request.destination === 'style' ||
      event.request.destination === 'script' ||
      event.request.destination === 'font' ||
      event.request.destination === 'image') {
    event.respondWith(
      caches.match(event.request).then(cached =>
        cached || fetch(event.request).then(resp => {
          const clone = resp.clone();
          caches.open(CACHE_NAME).then(c => c.put(event.request, clone));
          return resp;
        })
      )
    );
    return;
  }
});

// ═══════════════════════════════════════════════════════════════
// Push Notifications
// ═══════════════════════════════════════════════════════════════

self.addEventListener('push', event => {
  if (!event.data) return;
  try {
    const data = event.data.json();
    const options = {
      body: data.body || '',
      icon: data.icon || '/static/icons/icon-192.png',
      badge: data.badge || '/static/icons/icon-192.png',
      data: {
        url: data.url || '/',
        pk: data.pk || null,
      },
      vibrate: [200, 100, 200],
      tag: data.tag || 'koux-flexible',
      requireInteraction: data.requireInteraction || false,
      actions: data.actions || [],
    };
    event.waitUntil(
      self.registration.showNotification(data.title, options)
    );
  } catch (e) {
    console.warn('Push event error:', e);
  }
});

self.addEventListener('notificationclick', event => {
  event.notification.close();
  const url = event.notification.data?.url || '/';
  event.waitUntil(
    clients.matchAll({ type: 'window', includeUncontrolled: true })
      .then(windowClients => {
        // Focus existing window or open new one
        for (const client of windowClients) {
          if (client.url.includes(self.location.origin) && 'focus' in client) {
            return client.focus();
          }
        }
        if (clients.openWindow) return clients.openWindow(url);
      })
  );
});
