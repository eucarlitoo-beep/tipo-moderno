self.addEventListener("push", (event) => {
  let payload = {};
  try {
    payload = event.data ? event.data.json() : {};
  } catch {
    payload = { body: event.data?.text() ?? "" };
  }
  const url = typeof payload.url === "string" && payload.url.startsWith("/") ? payload.url : "/app/activity";
  event.waitUntil(self.registration.showNotification(payload.title || "Nexus", {
    body: payload.body || "Você tem uma nova atividade.",
    icon: "/favicon-32x32.png",
    badge: "/favicon-16x16.png",
    tag: payload.tag || "nexus-activity",
    data: { url },
  }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = new URL(event.notification.data?.url || "/app/activity", self.location.origin);
  event.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((windows) => {
    for (const client of windows) {
      if (new URL(client.url).origin === self.location.origin) {
        client.navigate(url.href);
        return client.focus();
      }
    }
    return self.clients.openWindow(url.href);
  }));
});
