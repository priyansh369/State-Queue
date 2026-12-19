// Minimal service worker: only used to show "your turn" notifications
// (Android Chrome can't show them any other way) and to bring the app back
// to the front when one is tapped. It does not cache anything.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const target = new URL(event.notification.data?.url || "/patient", self.location.origin).href;
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((windows) => {
      const open = windows.find((w) => w.url.startsWith(self.location.origin));
      if (open) {
        if ("navigate" in open && open.url !== target) open.navigate(target).catch(() => {});
        return open.focus();
      }
      return self.clients.openWindow(target);
    })
  );
});
