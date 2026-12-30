// Register the service worker, which makes the control app installable.
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js");
}

// A rule's condition rows show the inputs their fact takes: a list of
// values, or the two ends of a range (the catalog's rule screen).
function showConditionInputs(select) {
  const row = select.closest(".condition");
  const option = select.options[select.selectedIndex];
  if (row) row.dataset.kind = option ? option.dataset.kind || "" : "";
}
document.addEventListener("change", (event) => {
  if (event.target.matches(".condition-fact")) showConditionInputs(event.target);
});
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".condition-fact").forEach(showConditionInputs);
});

// What is picked in a field that is a list or chips: the option of a select,
// or the checked radio. Both carry the same data attributes.
function pickedIn(form, name) {
  const select = form.querySelector(`select[name="${name}"]`);
  return select ? select.options[select.selectedIndex] : form.querySelector(`input[name="${name}"]:checked`);
}
const isService = (field) => field.matches('select[name="service"]') || field.matches('input[name="service"]');

// The booking form shows the condition level only for a service that takes
// one (Full Detail and Interior Only), and the hand price and time only for
// a level priced by hand (decision 0103). The server checks both again.
function showBookingFields(form) {
  if (!form.querySelector('[name="service"]') || !form.querySelector('[name="condition_level"]')) return;
  const service = pickedIn(form, "service"), level = pickedIn(form, "condition_level");
  const takesLevel = Boolean(service && service.dataset.takesLevel);
  // A job with a custom price keeps its price fields where its service has no level.
  const custom = Boolean(service && form.dataset.customService && form.dataset.customService === service.value);
  const byHand = takesLevel ? Boolean(level && level.dataset.byQuote) : custom;
  form.querySelectorAll('[data-shows-with="condition"]').forEach((part) => { part.hidden = !takesLevel; });
  // Only a maintenance plan repeats; hidden, it isn't sent.
  form.querySelectorAll('[data-shows-with="repeat"]').forEach((part) => {
    part.hidden = !(service && service.dataset.repeats);
    part.disabled = part.hidden;
  });
  form.querySelectorAll('[data-shows-with="hand-price"]').forEach((part) => { part.hidden = !byHand; });
  // A condition priced by hand has its own price box.
  form.querySelectorAll('[data-shows-with="custom-price"]').forEach((part) => { part.hidden = byHand; });
}
// On Price & book, picking another service leaves the crew out of the
// request (a disabled field isn't sent), so the screen comes back with the
// new service's default crew picked. This runs before htmx sends the form.
document.addEventListener("change", (event) => {
  const target = event.target;
  if (!target.matches || !isService(target) || !target.form) return;
  const crew = target.form.querySelector("select[data-follows-service]");
  if (crew) crew.disabled = true;
  else target.form.querySelectorAll("[data-follows-service] input").forEach((chip) => { chip.disabled = true; });
}, true);

// Picking a service preselects its default crew; the crew can still be changed.
function preselectCrew(service) {
  const form = service.form;
  const picked = service.options ? service.options[service.selectedIndex] : service;
  if (!form || !picked || !picked.dataset.defaultCrew) return;
  const crew = form.querySelector('select[name="crew_size"]');
  if (crew) { crew.value = picked.dataset.defaultCrew; return; }
  const chip = form.querySelector(`input[name="crew_size"][value="${picked.dataset.defaultCrew}"]`);
  if (chip) chip.checked = true;
}
document.addEventListener("change", (event) => {
  const form = event.target.closest("[data-booking-form]");
  if (form && isService(event.target)) preselectCrew(event.target);
  if (form) showBookingFields(form);
});
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-booking-form]").forEach(showBookingFields);
});

// Move and a quote request: the bar by the button says the time picked, from the list or an Override.
function showPickedTime(form) {
  const picked = form.querySelector('input[name="start"]:checked');
  if (!picked) return;
  let clock = picked.dataset.clock || "";
  if (picked.dataset.time) {
    const [hour, minute] = document.getElementById(picked.dataset.time).value.split(":");
    clock = minute ? `${hour % 12 || 12}:${minute} ${hour < 12 ? "AM" : "PM"}` : "";
  }
  form.querySelector("[data-picked-time]").textContent = clock || "\u2013";
  form.querySelector("[data-picked-day]").textContent = picked.dataset.day;
}
["change", "htmx:afterSettle", "DOMContentLoaded"].forEach((moment) => document.addEventListener(moment, () => {
  document.querySelectorAll("[data-pick-time]").forEach(showPickedTime);
}));

// Booking a quote request: the time picked goes in the fields it books from,
// with the reason only from an Override.
document.addEventListener("submit", (event) => {
  const form = event.target.closest && event.target.closest("[data-books-time]");
  const picked = form && form.querySelector('input[name="start"]:checked');
  if (!picked) return;
  const isOverride = picked.value.startsWith("override-");
  const [day, listed] = isOverride ? [picked.value.replace("override-", ""), ""] : picked.value.split("T");
  const typed = (name) => { const field = isOverride && document.getElementById(`${name}-${day}`); return field ? field.value : ""; };
  form.querySelector('[name="book-date"]').value = day;
  form.querySelector('[name="book-time"]').value = listed || typed("time");
  form.querySelector('[name="book-override_reason"]').value = typed("reason");
});

// Reprice: a price typed is the owner's own, in the way the switch shows.
document.addEventListener("input", (event) => {
  const form = event.target.closest && event.target.closest("[data-reprice]");
  if (!form || event.target.name !== "price") return;
  const after = form.querySelector('input[name="price_is"][value="after"]');
  form.querySelector('input[name="price_in"]').value = after && after.checked ? "after" : "before";
  form.querySelector('input[name="priced"]').value = "";
  form.querySelector('input[name="kept_total"]').value = "";
});

// The review queue's "pick every model year on this page".
document.addEventListener("change", (event) => {
  if (!event.target.matches(".pick-all")) return;
  event.target.form.querySelectorAll('input[name="selected"]').forEach((box) => { box.checked = event.target.checked; });
});

// Popups: a button with data-opens="id" opens that dialog; data-closes
// closes the one it is in, changing nothing (the Cancel job popup).
document.addEventListener("click", (event) => {
  const opener = event.target.closest("[data-opens]");
  if (opener) {
    const dialog = document.getElementById(opener.dataset.opens);
    if (dialog && dialog.showModal) {
      event.preventDefault();
      dialog.showModal();
    }
    return;
  }
  const closer = event.target.closest("[data-closes]");
  if (closer) {
    event.preventDefault();
    closer.closest("dialog").close();
  }
});

// The home screen's Cancel link for a job Time Off covers opens the job's Cancel popup.
document.addEventListener("DOMContentLoaded", () => {
  if (window.location.hash !== "#cancel") return;
  const dialog = document.getElementById("cancel-dialog");
  if (dialog && dialog.showModal) dialog.showModal();
});

// The parts of one screen (Job, Price, Texts, Log): all are on the page and,
// on a phone, one shows at a time. A part's folds marked to open with it do.
function showPart(name) {
  const screen = document.querySelector("[data-parts]");
  if (!screen) return;
  screen.dataset.shown = name;
  screen.querySelectorAll("[data-part]").forEach((part) => {
    const shown = part.dataset.part.split(" ").includes(name);
    part.classList.toggle("is-shown", shown);
    if (shown && window.matchMedia("(max-width: 999px)").matches) {
      part.querySelectorAll("[data-opens-with-part]").forEach((fold) => { fold.open = true; });
    }
  });
  screen.querySelectorAll("[data-shows-part]").forEach((link) => {
    if (link.dataset.showsPart === name) link.setAttribute("aria-current", "page"); else link.removeAttribute("aria-current");
  });
  // A form that comes back to the part that was showing (the pricebook's draft).
  document.querySelectorAll("[data-shown-part]").forEach((field) => { field.value = name; });
}

// Something inside a part or a closed fold: show the part, open the fold,
// then go to it.
function reveal(target) {
  const part = target.closest("[data-part]");
  const fold = target.closest("details:not([open])");
  if (part) showPart(part.dataset.part.split(" ")[0]);
  if (fold) fold.open = true;
  if (fold || (part && part !== target)) target.scrollIntoView();
}

// A link to a part, or to something inside one or in a closed fold, such as
// an alert's link to the schedule's calendar flags.
function openLinkedPart() {
  const linked = window.location.hash.length > 1 && document.getElementById(decodeURIComponent(window.location.hash.slice(1)));
  if (linked) reveal(linked);
}
document.addEventListener("DOMContentLoaded", () => {
  const screen = document.querySelector("[data-parts]");
  if (screen) showPart(screen.dataset.parts);
  openLinkedPart();
  // A form that came back with an error opens the part that holds it.
  const wrong = screen && screen.querySelector('[data-part] .error, [data-part] [role="alert"]');
  if (wrong) reveal(wrong);
});
window.addEventListener("hashchange", openLinkedPart);
// Picking a part changes the address without a jump or a step in the history.
document.addEventListener("click", (event) => {
  const link = event.target.closest('[data-parts] a[href^="#"]');
  if (!link) return;
  event.preventDefault();
  window.history.replaceState(null, "", link.getAttribute("href"));
  openLinkedPart();
});

// A switch that saves as soon as it is tapped.
document.addEventListener("change", (event) => {
  if (event.target.matches && event.target.matches("[data-saves]")) event.target.form.requestSubmit();
});

// Today: the time on site counts up, and a page left open is asked for
// again when the app comes back into view, so it is never yesterday's.
function showTimeOnSite() {
  document.querySelectorAll("[data-on-site]").forEach((part) => {
    const minutes = Math.max(Math.floor((Date.now() - Date.parse(part.dataset.onSite)) / 60000), 0);
    const hours = Math.floor(minutes / 60);
    part.textContent = `On site ${hours ? `${hours} h ` : ""}${minutes % 60} min`;
  });
}
setInterval(showTimeOnSite, 60000);
const loadedAt = Date.now();
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState !== "visible" || !document.querySelector("[data-fresh]")) return;
  if (Date.now() - loadedAt > 5 * 60000) window.location.reload();
});

// Swiping left or right on the schedule moves to the next or previous days.
(() => {
  let startX = null, startY = null;
  document.addEventListener("touchstart", (event) => {
    if (!event.target.closest("[data-swipe-area]") || event.touches.length !== 1) { startX = null; return; }
    startX = event.touches[0].clientX;
    startY = event.touches[0].clientY;
  }, { passive: true });
  document.addEventListener("touchend", (event) => {
    if (startX === null) return;
    const dx = event.changedTouches[0].clientX - startX;
    const dy = event.changedTouches[0].clientY - startY;
    startX = null;
    if (Math.abs(dx) < 70 || Math.abs(dx) < 2 * Math.abs(dy)) return;
    const link = document.querySelector(`[data-swipe="${dx < 0 ? "next" : "previous"}"]`);
    if (link) window.location.href = link.href;
  });
})();

// Earlier days load above the Schedule list; keep the days in view where they were.
document.addEventListener("htmx:beforeSwap", (event) => {
  if (event.detail.target.matches("[data-earlier]")) {
    window.earlierSwap = { height: document.documentElement.scrollHeight, top: window.scrollY };
  }
});
document.addEventListener("htmx:afterSettle", () => {
  if (!window.earlierSwap) return;
  const { height, top } = window.earlierSwap;
  window.earlierSwap = null;
  window.scrollTo(0, top + document.documentElement.scrollHeight - height);
});

// The line at the current time on today's column moves each minute.
function placeNowLine() {
  document.querySelectorAll(".timegrid").forEach((grid) => {
    const line = grid.querySelector(".now-line");
    if (!line) return;
    const first = Number(grid.dataset.firstMinute), last = Number(grid.dataset.lastMinute);
    const parts = new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", hour: "numeric", minute: "numeric", hourCycle: "h23" }).formatToParts(new Date());
    const minute = Number(parts.find((p) => p.type === "hour").value) * 60 + Number(parts.find((p) => p.type === "minute").value);
    line.hidden = minute < first || minute > last;
    line.style.top = `${((minute - first) / (last - first)) * 100}%`;
  });
}
document.addEventListener("DOMContentLoaded", () => {
  placeNowLine();
  setInterval(placeNowLine, 60000);
});

// The Notifications screen's "Turn on notifications on this device"
// (decision 0140): asks the browser for permission, subscribes it with the
// server's public VAPID key and gives the server the subscription. The
// calendar worker sends the pushes; the service worker shows them.
(() => {
  const form = document.querySelector("[data-push]");
  if (!form) return;
  const state = form.querySelector("[data-push-state]");
  const on = form.querySelector("[data-push-on]");
  const off = form.querySelector("[data-push-off]");
  const key = form.dataset.publicKey;
  const known = JSON.parse(document.getElementById("push-endpoints").textContent);
  const say = (text) => { state.textContent = text; };
  if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
    say("This browser can't show notifications. On a phone, install the app and open it from the home screen.");
    return;
  }
  if (!key) {
    say("Notifications aren't set up on the server yet (VAPID_PUBLIC_KEY).");
    return;
  }
  const keyBytes = (text) => {
    const base64 = text.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (text.length % 4)) % 4);
    return Uint8Array.from(atob(base64), (ch) => ch.charCodeAt(0));
  };
  const sameKey = (subscription) => {
    const used = subscription.options && subscription.options.applicationServerKey;
    if (!used) return true;
    const a = new Uint8Array(used), b = keyBytes(key);
    return a.length === b.length && a.every((value, i) => value === b[i]);
  };
  const post = async (url, fields) => {
    const body = new FormData();
    body.append("csrfmiddlewaretoken", form.querySelector('[name="csrfmiddlewaretoken"]').value);
    Object.entries(fields).forEach(([name, value]) => body.append(name, value));
    const response = await fetch(url, { method: "POST", body, credentials: "same-origin" });
    if (!response.ok) throw new Error(await response.text());
  };
  const show = (subscription) => {
    const blocked = Notification.permission === "denied";
    const isOn = Boolean(subscription) && known.includes(subscription.endpoint) && sameKey(subscription) && Notification.permission === "granted";
    on.hidden = blocked || isOn;
    off.hidden = !isOn;
    say(blocked ? "Notifications are blocked for this app. Allow them in the browser's or phone's settings for this site, then come back."
      : isOn ? "On: this device gets your notifications." : "Off on this device.");
  };
  const registration = () => navigator.serviceWorker.ready;
  registration().then((reg) => reg.pushManager.getSubscription()).then(show).catch(() => say("Couldn't check this device."));
  on.addEventListener("click", async () => {
    on.disabled = true;
    try {
      if (await Notification.requestPermission() !== "granted") {
        show(null);
        return;
      }
      const reg = await registration();
      let subscription = await reg.pushManager.getSubscription();
      // One made with an older key, or that the server no longer has, is made again.
      if (subscription && (!sameKey(subscription) || !known.includes(subscription.endpoint))) {
        await subscription.unsubscribe();
        subscription = null;
      }
      subscription = subscription || await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key) });
      const json = subscription.toJSON();
      await post(form.dataset.subscribeUrl, { endpoint: json.endpoint, p256dh: json.keys.p256dh, auth: json.keys.auth });
      window.location.reload();
    } catch (error) {
      say(`Couldn't turn them on: ${error.message || error}`);
    } finally {
      on.disabled = false;
    }
  });
  off.addEventListener("click", async () => {
    off.disabled = true;
    try {
      const subscription = await (await registration()).pushManager.getSubscription();
      if (subscription) {
        await post(form.dataset.unsubscribeUrl, { endpoint: subscription.endpoint });
        await subscription.unsubscribe();
      }
      window.location.reload();
    } catch (error) {
      say(`Couldn't turn them off: ${error.message || error}`);
      off.disabled = false;
    }
  });
})();

// Arrived and Completed on the job screen (decision 0141): one location
// reading, if allowed, sent with the tap. The server keeps only the
// distance from the job's address. Without permission, or after 10
// seconds, the tap goes without it.
document.addEventListener("submit", (event) => {
  const form = event.target.closest("form[data-locate]");
  if (!form || form.dataset.located || !navigator.geolocation) return;
  event.preventDefault();
  const send = () => { form.dataset.located = "yes"; form.requestSubmit ? form.requestSubmit() : form.submit(); };
  navigator.geolocation.getCurrentPosition((position) => {
    form.querySelector('[name="latitude"]').value = position.coords.latitude;
    form.querySelector('[name="longitude"]').value = position.coords.longitude;
    send();
  }, send, { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 });
});

// A gift card's screen (decision 0146): copy the code, or print only the card.
document.addEventListener("click", (event) => {
  const copier = event.target.closest("[data-copy]");
  if (copier && navigator.clipboard) {
    event.preventDefault();
    navigator.clipboard.writeText(copier.dataset.copy).then(() => {
      const label = copier.textContent;
      copier.textContent = "Copied";
      setTimeout(() => { copier.textContent = label; }, 2000);
    });
    return;
  }
  if (event.target.closest("[data-print-card]")) {
    event.preventDefault();
    document.body.classList.add("printing-card");
    window.print();
    document.body.classList.remove("printing-card");
  }
});

// Account, Notifications (decision 0148): the digest's time is grayed out
// while the morning digest is off.
document.addEventListener("change", (event) => {
  const box = event.target.closest("[data-enables]");
  if (!box) return;
  const target = document.getElementById(box.dataset.enables);
  if (target) target.disabled = !box.checked;
});

// The /phone/ page (decision 0149): a call or text button on an Android
// phone without Quo lands here with the plain tel: or sms: link after the
// "#". Only a link of that shape is opened; the button stays in case the
// browser wants a tap.
document.addEventListener("DOMContentLoaded", () => {
  const button = document.querySelector("[data-phone-fallback]");
  if (!button) return;
  let target = "";
  try { target = decodeURIComponent(location.hash.slice(1)); } catch (error) { target = ""; }
  if (!/^(tel:\+1\d{10}|sms:\+1\d{10}(\?&body=[^#]*)?)$/.test(target)) {
    document.querySelector("[data-phone-missing]").hidden = false;
    return;
  }
  button.href = target;
  button.textContent = target.startsWith("tel:") ? "Call " + target.slice(4) : "Text " + target.slice(4).split("?")[0];
  button.hidden = false;
  location.replace(target);
});

// The Alerts count (docs/guides/control-app-ui.md), on the bell and on the
// sidebar's Alerts row: the open action items, asked for again when the app
// comes back into view and every minute, so it changes without a reload.
function refreshAlerts() {
  const links = [...document.querySelectorAll('[data-tab="alerts"][data-count-url]')];
  if (!links.length || document.visibilityState === "hidden") return;
  fetch(links[0].dataset.countUrl, { headers: { Accept: "application/json" }, credentials: "same-origin" })
    .then((response) => (response.ok ? response.json() : null))
    .then((data) => {
      if (!data) return;
      const count = Number(data.count) || 0;
      links.forEach((link) => {
        const badge = link.querySelector("[data-badge]");
        const words = link.querySelector("[data-badge-words]");
        if (badge) { badge.textContent = String(count); badge.hidden = count === 0; }
        if (words) words.textContent = count ? `, ${count} open` : "";
      });
    })
    .catch(() => {});
}
window.addEventListener("focus", refreshAlerts);
document.addEventListener("visibilitychange", refreshAlerts);
setInterval(refreshAlerts, 60 * 1000);

// Phone fields format as you type, to (###) ###-####, as on the website's
// booking form (site/src/scripts/booking/dom.js). The server keeps the 10
// digits. The cursor stays after the same digit.
function formatPhone(text) {
  let digits = text.replace(/\D/g, "");
  if (digits.length === 11 && digits.startsWith("1")) digits = digits.slice(1);
  digits = digits.slice(0, 10);
  if (!digits) return "";
  if (digits.length < 4) return `(${digits}`;
  if (digits.length < 7) return `(${digits.slice(0, 3)}) ${digits.slice(3)}`;
  return `(${digits.slice(0, 3)}) ${digits.slice(3, 6)}-${digits.slice(6)}`;
}
document.addEventListener("input", (event) => {
  const field = event.target;
  if (!field.matches || !field.matches("input[data-phone]")) return;
  let text = field.value;
  let before = text.slice(0, field.selectionStart ?? text.length).replace(/\D/g, "").length;
  // Backspace over a bracket, space or dash removes the digit before it.
  if (event.inputType === "deleteContentBackward" && text.replace(/\D/g, "") === field.dataset.digits && before > 0) {
    const digits = text.replace(/\D/g, "");
    text = digits.slice(0, before - 1) + digits.slice(before);
    before -= 1;
  }
  const formatted = formatPhone(text);
  field.dataset.digits = formatted.replace(/\D/g, "");
  if (formatted === field.value) return;
  field.value = formatted;
  let caret = 0;
  for (let seen = 0; caret < formatted.length && seen < before; caret++) {
    if (/\d/.test(formatted[caret])) seen++;
  }
  if (document.activeElement === field) field.setSelectionRange(caret, caret);
});
document.addEventListener("focusin", (event) => {
  if (event.target.matches && event.target.matches("input[data-phone]")) event.target.dataset.digits = event.target.value.replace(/\D/g, "");
});

// Schedule under More, Hours (decisions 0158 and 0183): a day's line follows its
// switch and its times, "8:00–6:00 · latest start 9:00" or Closed. A closed
// day's times are off, and a day opened with none set shows them to pick.
document.addEventListener("change", (event) => {
  const box = event.target.closest && event.target.closest("[data-day-hours]");
  if (!box) return;
  const open = box.querySelector("[data-day-toggle]").checked;
  const times = [...box.querySelectorAll("select")];
  times.forEach((select) => { select.disabled = !open; });
  const [opens, closes, latest] = times.map(({ value }) => value && `${value.slice(0, 2) % 12 || 12}:${value.slice(3)}`);
  const set = opens && closes && latest;
  box.classList.toggle("is-closed", !open);
  box.querySelector("[data-day-state]").textContent = !open ? "Closed" : set ? `${opens}–${closes} · latest start ${latest}` : "Pick the hours";
  if (open && !set) box.querySelector("details").open = true;
});

// A settings fold's value is the saved one, so a change inside it says so
// until it is saved.
document.addEventListener("change", (event) => {
  const fold = event.target.closest && event.target.closest("details:has(> summary [data-fold-value])");
  if (fold) fold.querySelector("[data-fold-value]").textContent = "Not saved yet";
});

// A record's Current switch (decision 0168): its words follow it, such as
// Current or Previous for an address. On the customer page it also saves
// at once (htmx) and the section is drawn again.
document.addEventListener("change", (event) => {
  const toggle = event.target;
  if (!toggle.matches || !toggle.matches("[data-switch]")) return;
  const state = toggle.closest("label").querySelector("[data-switch-state]");
  state.textContent = toggle.checked ? state.dataset.on : state.dataset.off;
});

// More, Find a setting (decision 0176): as you type, only the rows whose name
// or keywords have every word typed stay, and a group with none is hidden.
function findSettings(box) {
  const words = box.value.toLowerCase().split(/\s+/).filter(Boolean);
  let shown = 0;
  document.querySelectorAll("[data-setting-group]").forEach((group) => {
    let here = 0;
    group.querySelectorAll("[data-setting]").forEach((row) => {
      const text = row.dataset.setting.toLowerCase();
      row.hidden = !words.every((word) => text.includes(word));
      if (!row.hidden) here += 1;
    });
    group.hidden = here === 0;
    shown += here;
  });
  const none = document.querySelector("[data-no-setting]");
  if (none) none.hidden = shown > 0;
}
document.addEventListener("input", (event) => {
  if (event.target.matches && event.target.matches("[data-find-setting]")) findSettings(event.target);
});
// Coming back to More, the browser may fill in what was typed before.
window.addEventListener("pageshow", () => {
  const box = document.querySelector("[data-find-setting]");
  if (box && box.value) findSettings(box);
});

// Closed days (decision 0197): under Reason for customers, the sentence the
// website will show, as it is typed. The website writes its own, in
// site/src/lib/closures.js; tools/test-app-js.mjs checks the two agree.
function closedSentence(first, last, note) {
  const reason = note.trim().replace(/^closed for(\s+|$)/i, "").replace(/[\s.]+$/, "");
  if (!reason || !first || (last && last < first)) return "";
  const words = (day) => new Date(`${day}T12:00:00`).toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" });
  const dates = !last || last === first ? `on ${words(first)}` : `${words(first)} through ${words(last)}`;
  return `We will be closed ${dates} for ${reason}.`;
}
// The same day in another year; Feb 29 falls on Feb 28 in a year without one.
function inYear(day, year) {
  const leap = new Date(year, 1, 29).getMonth() === 1;
  return `${year}${day.slice(4) === "-02-29" && !leap ? "-02-28" : day.slice(4)}`;
}
function showClosedSentence(box, today) {
  const line = box.querySelector("[data-closed-sentence]");
  const field = (name) => box.querySelector(`[name="${name}"]`);
  if (!line) return;
  let first = field("date").value, last = field("last_date").value || first;
  // A yearly one: the next time it comes, as its weekday changes.
  if (first && last >= first && field("repeats_yearly").checked) {
    const [from, span] = [first, last.slice(0, 4) - first.slice(0, 4)], to = last;
    for (let year = Number(from.slice(0, 4)); last < today; ) {
      year += 1;
      [first, last] = [inYear(from, year), inYear(to, year + span)];
    }
  }
  line.textContent = closedSentence(first, last, field("customer_note").value);
}
// Today in Eastern time, as YYYY-MM-DD.
const easternToday = () => new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
["input", "change"].forEach((type) => document.addEventListener(type, (event) => {
  const box = event.target.closest && event.target.closest(".closed-day");
  if (box) showClosedSentence(box, easternToday());
}));
window.addEventListener("pageshow", () => document.querySelectorAll(".closed-day").forEach((box) => showClosedSentence(box, easternToday())));

// The receipt email's frame (decision 0203) is as tall as the email in it,
// so the screen scrolls and the frame doesn't.
function fitFrame(frame) {
  const page = frame.contentDocument && frame.contentDocument.documentElement;
  if (!page) return;
  frame.style.height = "0";
  frame.style.height = `${page.scrollHeight + 2}px`;
}
const fitFrames = () => document.querySelectorAll("iframe[data-fits]").forEach(fitFrame);
["load", "resize"].forEach((moment) => window.addEventListener(moment, fitFrames));
