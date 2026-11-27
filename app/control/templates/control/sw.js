{% load static %}// The control app's service worker: it lets Chrome install the app and shows
// a "can't reach the control app" page when the server is out of reach, such
// as when Tailscale is off. It keeps no customer data: only the offline page
// is cached, and every other page always comes from the server.
//
// It also shows the push notifications (decision 0140). Each push is
// {title, body, url, tag?, actions?}: tapping it opens url, and each action,
// {action, title, url, post?}, is a button that opens its own url, or, with
// post, posts to it (a signed link: decision 0141) and shows the answer,
// opening the screen the answer names. The calendar worker sends them,
// already cut to what a lock screen may show.
const CACHE = "dixie-offline-v1";
const OFFLINE = "{% url 'offline' %}";
const ICON = "{% static 'control/icons/icon-192.png' %}";

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.add(OFFLINE)));
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  if (event.request.mode === "navigate") {
    event.respondWith(fetch(event.request).catch(() => caches.match(OFFLINE)));
  }
});

self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch (error) {
    data = {};
  }
  const actions = Array.isArray(data.actions) ? data.actions.filter((a) => a && a.action && a.title) : [];
  const options = {
    body: data.body || "",
    icon: ICON,
    data: { url: data.url || "/", actions },
    actions: actions.map((a) => ({ action: a.action, title: a.title })),
  };
  if (data.tag) {
    options.tag = data.tag;
    options.renotify = true;
  }
  event.waitUntil(self.registration.showNotification(data.title || "Dixie Detail", options));
});

// Only this app's own screens, or an https page such as the Quo app.
function safeUrl(url) {
  try {
    const target = new URL(url || "/", self.location.origin);
    if (target.origin === self.location.origin || target.protocol === "https:") return target.href;
  } catch (error) {
    // Fall through to the home screen.
  }
  return new URL("/", self.location.origin).href;
}

async function openScreen(url) {
  if (new URL(url).origin === self.location.origin) {
    const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const client of windows) {
      try {
        await client.focus();
        if (await client.navigate(url)) return;
      } catch (error) {
        // An uncontrolled window can't be sent elsewhere: open a new one.
      }
    }
  }
  await self.clients.openWindow(url);
}

// A button that does its job at once, such as Arrived: post to its signed
// link while signed in, then say what happened. Anything else (signed out,
// no Tailscale, an error) opens the notification's own screen instead.
async function act(action, fallback) {
  try {
    const target = new URL(action.url, self.location.origin);
    if (target.origin !== self.location.origin) throw new Error("not this app");
    const response = await fetch(target.href, { method: "POST", credentials: "include", headers: { Accept: "application/json" } });
    const type = response.headers.get("Content-Type") || "";
    if (!type.includes("application/json")) throw new Error("not signed in");
    const answer = await response.json();
    if (!response.ok) throw new Error(answer.message || "refused");
    if (answer.message) {
      await self.registration.showNotification(answer.message, { icon: ICON, tag: "done", data: { url: answer.open || fallback, actions: [] } });
    }
    if (answer.open) await openScreen(safeUrl(answer.open));
  } catch (error) {
    await openScreen(safeUrl(fallback));
  }
}

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const data = event.notification.data || {};
  const chosen = (data.actions || []).find((a) => a.action === event.action);
  if (chosen && chosen.post) {
    event.waitUntil(act(chosen, data.url));
    return;
  }
  event.waitUntil(openScreen(safeUrl((chosen && chosen.url) || data.url)));
});
