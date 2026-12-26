/* SirisOS service worker:
   - keeps the app itself (the page and its scripts) so SirisOS opens with no
     signal; the data comes from the app's own on-device cache (api/resource.ts).
     /api/ is never touched here.
   - shows phone notifications sent by SirisOS (push/notifier.py) and opens
     the right screen when one is tapped.
   - runs a notification's buttons (Done, Snooze...: push/actions.py) right
     here, with the signed token in its /act?t= link; no sign-in needed.
     iPhone shows no buttons, so a tap opens that /act page instead. */

const SHELL = "sirisos-shell-v3";
// 11.4: every screen's code is kept (Get ready for offline opens them all), so there's room for all of it.
const MAX_ASSETS = 400;

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) =>
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith("sirisos-shell-") && k !== SHELL).map((k) => caches.delete(k))))
      .then(() => caches.open(SHELL))
      // NEXT_VERSION: a kept copy that isn't the app (the server's check, from reloading /health) goes.
      .then((c) => c.match("/").then((kept) => (kept && !isPage(kept) ? c.delete("/") : undefined)))
      .catch(() => undefined)
      .then(() => self.clients.claim()),
  ),
);

/** The app's own page, not a file or an answer from the server that was opened by its address. */
const isPage = (response) => (response.headers.get("content-type") || "").startsWith("text/html");
/** Pages the server makes itself: the offline copy is never one of these. */
const NOT_THE_APP = /^\/(docs|redoc)(\/|$)/;

async function trim(cache) {
  const keys = (await cache.keys()).filter((r) => new URL(r.url).pathname.startsWith("/assets/"));
  await Promise.all(keys.slice(0, Math.max(0, keys.length - MAX_ASSETS)).map((r) => cache.delete(r)));
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin || url.pathname.startsWith("/api/")) return;

  // The page: always try the network (so updates arrive), fall back to the last copy.
  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response.ok && isPage(response) && !NOT_THE_APP.test(url.pathname)) {
            const copy = response.clone();  // now: once the page has started reading it, it can't be copied
            caches.open(SHELL).then((c) => c.put("/", copy)).catch(() => undefined);
          }
          return response;
        })
        .catch(() => caches.open(SHELL).then((c) => c.match("/")).then((r) => r || Response.error())),
    );
    return;
  }

  // Hashed scripts and styles never change: cache first.
  if (url.pathname.startsWith("/assets/")) {
    event.respondWith(
      caches.open(SHELL).then(async (cache) => {
        const hit = await cache.match(request);
        if (hit) return hit;
        const response = await fetch(request);
        if (response.ok) cache.put(request, response.clone()).then(() => trim(cache));
        return response;
      }),
    );
    return;
  }

  // 11.4: icons, images and fonts from the app itself: the network when there is one, the kept copy when there isn't.
  if (/\.(png|svg|jpe?g|webp|gif|ico|woff2?|webmanifest)$/.test(url.pathname)) {
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response.ok) caches.open(SHELL).then((c) => c.put(request, response.clone()));
          return response;
        })
        .catch(() => caches.open(SHELL).then((c) => c.match(request)).then((r) => r || Response.error())),
    );
  }
});

self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch {
    data = { title: "SirisOS", body: event.data ? event.data.text() : "" };
  }
  // Tell open pages it arrived (the access check waits for its test, 3.9).
  const tell = self.clients.matchAll({ type: "window", includeUncontrolled: true })
    .then((windows) => windows.forEach((w) => w.postMessage({ type: "push", tag: data.tag || null })));
  event.waitUntil(Promise.all([tell, self.registration.showNotification(data.title || "SirisOS", {
      body: data.body || "",
      icon: "/siris-icon.png",
      badge: "/siris-icon.png",
      tag: data.tag || undefined,
      actions: Array.isArray(data.actions) ? data.actions.slice(0, 2) : [],
      data: { url: data.url || "/", key: data.key || null },
    })]),
  );
});

async function press(notification, action) {
  const link = new URL((notification.data && notification.data.url) || "/", self.location.origin);
  const response = await fetch("/api/v1/push/act", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token: link.searchParams.get("t"), action }),
  });
  const body = await response.json().catch(() => ({}));
  await self.registration.showNotification(response.ok ? notification.title : "SirisOS couldn't do that", {
    body: response.ok ? body.message || "Done." : body.detail || "Open SirisOS to try again.",
    icon: "/siris-icon.png",
    badge: "/siris-icon.png",
    tag: notification.tag || undefined,
    silent: true,
    data: { url: response.ok ? body.url || "/" : link.href },
  });
}

// 10.6: tell SirisOS a notification was opened, so kinds you never open move to the roundup.
function opened(notification) {
  const key = notification.data && notification.data.key;
  if (!key) return Promise.resolve();
  return fetch("/api/v1/push/act/opened", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key }) }).catch(() => undefined);
}

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(opened(event.notification));
  if (event.action) {
    event.waitUntil(press(event.notification, event.action));
    return;
  }
  const url = new URL((event.notification.data && event.notification.data.url) || "/", self.location.origin).href;
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((windows) => {
      for (const win of windows) {
        if (new URL(win.url).origin === self.location.origin && "focus" in win) {
          win.navigate(url).catch(() => undefined);
          return win.focus();
        }
      }
      return self.clients.openWindow(url);
    }),
  );
});
