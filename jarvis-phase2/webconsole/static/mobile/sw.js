self.addEventListener('push', (event) => {
  let payload = {};
  try { payload = event.data?.json() || {}; } catch (_) { payload = {}; }
  event.waitUntil(self.registration.showNotification(payload.title || 'L’carlie bildirimi', {
    body: payload.body || 'Yeni bir bildirim var.',
    icon: '/iphone-icon.png',
    tag: payload.tag || 'jarvis',
    // 09.12.2026: onay dışındaki bildirime dokununca bildirim listesi açılır
    // (önce her bildirim Onaylar'ı açıyordu; Farmazon bildirimi okunamadı).
    data: { url: String(payload.tag || '').startsWith('reminder-')
      ? '/mobile/index.html?tab=chat&mode=personal'
      : String(payload.tag || '').startsWith('approval-')
        ? '/mobile/index.html?tab=approvals'
        : '/mobile/index.html?bildirim=1' },
  }));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  event.waitUntil(clients.openWindow(event.notification.data?.url || '/mobile/index.html?tab=approvals'));
});
