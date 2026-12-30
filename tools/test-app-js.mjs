// Tests the control app's script (app/control/static/control/app.js) in
// node, with a stand-in page: phone fields format as you type, to
// (###) ###-####, the cursor staying after the same digit, and picking a
// service preselects its default crew (on the booking screen) or leaves the
// crew out so the server picks it (on Check availability), and a business
// hours day switches between Open and Closed (Scheduling settings), and a
// record's Current switch reads Current or Previous (customer page), and the
// Alerts count changes on the bell and in the sidebar alike, and Find a
// setting on More leaves the rows that match, and Move's bar says the time
// picked, and a price typed on Reprice is the owner's own, and a link to a part in a
// closed fold opens it, and Today's time on site counts up, and a closed day's
// sentence for customers follows the reason and is the website's own. Needs node; no
// browser, no network.
// Run by tools/run-tests.sh, or on its own:  node tools/test-app-js.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";
import { noteSentence } from "../site/src/lib/closures.js";

const source = readFileSync(new URL("../app/control/static/control/app.js", import.meta.url), "utf8");

// The page: listeners are kept so a test can fire an event at them.
function load() {
  const listeners = {};
  const document = {
    activeElement: null,
    addEventListener: (type, listener) => (listeners[type] ??= []).push(listener),
    querySelector: () => null,
    querySelectorAll: () => [],
    getElementById: () => null,
  };
  const context = { document, navigator: {}, window: { addEventListener() {} }, setInterval() {}, fetch: async () => ({ ok: false }) };
  vm.runInNewContext(source, context);
  const fire = (type, event) => (listeners[type] ?? []).forEach((listener) => listener(event));
  return { context, document, fire };
}

// A phone field: <input data-phone>, with a cursor.
function phoneField(document) {
  const field = {
    value: "", dataset: {}, selectionStart: 0,
    matches: (selector) => selector === "input[data-phone]",
    setSelectionRange(start) { this.selectionStart = start; },
  };
  document.activeElement = field;
  return field;
}

// Types text at the cursor, as the browser does before the input event.
function type(fire, field, text) {
  for (const character of text) {
    const at = field.selectionStart;
    field.value = field.value.slice(0, at) + character + field.value.slice(at);
    field.selectionStart = at + 1;
    fire("input", { target: field, inputType: "insertText" });
  }
}

function backspace(fire, field) {
  const at = field.selectionStart;
  field.value = field.value.slice(0, at - 1) + field.value.slice(at);
  field.selectionStart = at - 1;
  fire("input", { target: field, inputType: "deleteContentBackward" });
}

test("formatPhone gives (###) ###-#### as the digits come", () => {
  const { context } = load();
  const cases = {
    "": "", "4": "(4", "423": "(423", "4235": "(423) 5", "423555": "(423) 555", "4235550": "(423) 555-0",
    "4235550142": "(423) 555-0142", "14235550142": "(423) 555-0142", "+1 423-555-0142": "(423) 555-0142",
    "423.555.0142": "(423) 555-0142", "42355501429": "(423) 555-0142", "phone": "",
  };
  for (const [typed, shown] of Object.entries(cases)) assert.equal(context.formatPhone(typed), shown, typed);
});

test("a phone field formats as you type", () => {
  const { document, fire } = load();
  const field = phoneField(document);
  fire("focusin", { target: field });
  type(fire, field, "4235550142");
  assert.equal(field.value, "(423) 555-0142");
  assert.equal(field.selectionStart, field.value.length);
});

test("a pasted number is formatted", () => {
  const { document, fire } = load();
  const field = phoneField(document);
  field.value = "+1 423 555 0142";
  field.selectionStart = field.value.length;
  fire("input", { target: field, inputType: "insertFromPaste" });
  assert.equal(field.value, "(423) 555-0142");
});

test("backspace removes digits, and the digit before a dash", () => {
  const { document, fire } = load();
  const field = phoneField(document);
  type(fire, field, "4235550142");
  backspace(fire, field);
  assert.equal(field.value, "(423) 555-014");
  field.selectionStart = "(423) 555-".length;
  backspace(fire, field);
  assert.equal(field.value, "(423) 550-14");
  assert.equal(field.selectionStart, "(423) 55".length);
});

test("typing in the middle keeps the cursor after the typed digit", () => {
  const { document, fire } = load();
  const field = phoneField(document);
  type(fire, field, "423555014");
  field.selectionStart = 1;
  type(fire, field, "9");
  assert.equal(field.value, "(942) 355-5014");
  assert.equal(field.selectionStart, 2);
});

test("other fields are left alone", () => {
  const { fire } = load();
  const field = { value: "4235550142", dataset: {}, matches: () => false };
  fire("input", { target: field, inputType: "insertText" });
  assert.equal(field.value, "4235550142");
});

test("on Check availability, another service leaves the crew out so its default comes back", () => {
  const { fire } = load();
  const crew = { disabled: false };
  const form = { querySelector: (selector) => (selector === "select[data-follows-service]" ? crew : null) };
  const service = { form, matches: (selector) => selector === 'select[name="service"]', closest: () => null };
  fire("change", { target: service });
  assert.equal(crew.disabled, true);
  const add_on = { form, matches: () => false, closest: () => null };
  crew.disabled = false;
  fire("change", { target: add_on });
  assert.equal(crew.disabled, false);
});

test("picking a service preselects its default crew", () => {
  const { fire } = load();
  const crew = { value: "1" };
  const form = { querySelector: (selector) => (selector === 'select[name="crew_size"]' ? crew : null), querySelectorAll: () => [] };
  const service = {
    form, selectedIndex: 1, options: [{ dataset: {} }, { dataset: { defaultCrew: "2" } }],
    matches: (selector) => selector === 'select[name="service"]',
    closest: (selector) => (selector === "[data-booking-form]" ? form : null),
  };
  fire("change", { target: service });
  assert.equal(crew.value, "2");
});

test("a day's line on Schedule, under More, follows its switch and its times", () => {
  const { fire } = load();
  const classes = new Set();
  const state = { textContent: "8:00–6:00 · latest start 9:00" };
  const selects = ["08:00", "18:00", "09:00"].map((value) => ({ value, disabled: false }));
  const toggle = { checked: false }, details = { open: false };
  const box = {
    classList: { toggle: (name, on) => (on ? classes.add(name) : classes.delete(name)) },
    querySelector: (selector) => ({ "[data-day-state]": state, "[data-day-toggle]": toggle, details })[selector],
    querySelectorAll: (selector) => (selector === "select" ? selects : []),
  };
  const target = { matches: () => false, closest: (selector) => (selector === "[data-day-hours]" ? box : null) };
  const change = () => fire("change", { target });
  change();
  assert.equal(state.textContent, "Closed");
  assert.ok(classes.has("is-closed"));
  assert.ok(selects.every((select) => select.disabled));
  toggle.checked = true;
  selects[2].value = "12:30";
  change();
  assert.equal(state.textContent, "8:00–6:00 · latest start 12:30");
  assert.ok(!classes.has("is-closed"));
  assert.ok(selects.every((select) => !select.disabled));
  assert.ok(!details.open);
  // Opened with no times set, the line opens to pick them.
  selects.forEach((select) => { select.value = ""; });
  change();
  assert.equal(state.textContent, "Pick the hours");
  assert.ok(details.open);
});

test("a settings fold says a change inside it isn't saved yet", () => {
  const { fire } = load();
  const value = { textContent: "60 min" };
  const fold = { querySelector: () => value };
  fire("change", { target: { matches: () => false, closest: (selector) => (selector.includes("[data-fold-value]") ? fold : null) } });
  assert.equal(value.textContent, "Not saved yet");
});

test("a record's Current switch reads its own words, such as Current or Previous", () => {
  const { fire } = load();
  const state = { textContent: "Current", dataset: { on: "Current", off: "Previous" } };
  const label = { querySelector: (selector) => (selector === "[data-switch-state]" ? state : null) };
  const toggle = {
    checked: false, form: null,
    matches: (selector) => selector === "[data-switch]",
    closest: (selector) => (selector === "label" ? label : null),
  };
  fire("change", { target: toggle });
  assert.equal(state.textContent, "Previous");
  toggle.checked = true;
  fire("change", { target: toggle });
  assert.equal(state.textContent, "Current");
});

test("the Alerts count changes on the bell and in the sidebar alike", async () => {
  const { context, document } = load();
  const link = () => {
    const badge = { textContent: "0", hidden: true }, words = { textContent: "" };
    return { dataset: { countUrl: "/alerts/count/" }, badge, words, querySelector: (selector) => (selector === "[data-badge]" ? badge : words) };
  };
  const links = [link(), link()];
  document.querySelectorAll = (selector) => (selector === '[data-tab="alerts"][data-count-url]' ? links : []);
  let asked = 0, count = 3;
  context.fetch = async (url) => { asked += 1; assert.equal(url, "/alerts/count/"); return { ok: true, json: async () => ({ count }) }; };
  const settled = () => new Promise((resolve) => setImmediate(resolve));
  context.refreshAlerts();
  await settled();
  assert.equal(asked, 1);
  for (const { badge, words } of links) {
    assert.equal(badge.textContent, "3");
    assert.equal(badge.hidden, false);
    assert.equal(words.textContent, ", 3 open");
  }
  count = 0;
  context.refreshAlerts();
  await settled();
  for (const { badge, words } of links) {
    assert.equal(badge.hidden, true);
    assert.equal(words.textContent, "");
  }
  // Signed out there is neither, and nothing is asked for.
  document.querySelectorAll = () => [];
  context.refreshAlerts();
  assert.equal(asked, 2);
});

test("Find a setting leaves the rows whose name or keywords have every word", () => {
  const { document, fire } = load();
  const row = (setting) => ({ dataset: { setting }, hidden: false });
  const group = (...rows) => ({ rows, hidden: false, querySelectorAll: () => rows });
  const texts = row("Texts sms quiet hours wording"), consent = row("Consent opt in");
  const rules = row("Schedule booking rules lead time business hours");
  const groups = [group(texts, consent), group(rules)];
  const none = { hidden: true };
  document.querySelectorAll = (selector) => (selector === "[data-setting-group]" ? groups : []);
  document.querySelector = (selector) => (selector === "[data-no-setting]" ? none : null);
  const typed = (value) => fire("input", { target: { value, dataset: {}, matches: (selector) => selector === "[data-find-setting]" } });
  typed("Quiet hours");
  assert.deepEqual([texts.hidden, consent.hidden, rules.hidden], [false, true, true]);
  assert.deepEqual(groups.map((found) => found.hidden), [false, true]);
  typed(" lead  time ");
  assert.deepEqual([texts.hidden, rules.hidden], [true, false]);
  typed("zebra");
  assert.equal(none.hidden, false);
  typed("");
  assert.deepEqual([texts.hidden, consent.hidden, rules.hidden, none.hidden], [false, false, false, true]);
});

// Move: the bar by the button says the time picked in the list, or typed in an Override.
test("the bar on Move says the time picked", () => {
  const { document, fire } = load();
  const time = { textContent: "\u2013" }, day = { textContent: "Pick a time" };
  let picked = null;
  const form = { querySelector: (selector) => ({ "[data-picked-time]": time, "[data-picked-day]": day })[selector] ?? picked };
  document.querySelectorAll = (selector) => (selector === "[data-pick-time]" ? [form] : []);
  const event = { target: { matches: () => false, closest: () => null, classList: { contains: () => false }, dataset: {} } };
  fire("htmx:afterSettle", event);
  assert.equal(day.textContent, "Pick a time");
  picked = { dataset: { clock: "8:30 AM", day: "Dec 29 \u2013 Tue" } };
  fire("htmx:afterSettle", event);
  assert.deepEqual([time.textContent, day.textContent], ["8:30 AM", "Dec 29 \u2013 Tue"]);
  const field = { value: "" };
  document.getElementById = (id) => (id === "time-2026-12-30" ? field : null);
  picked = { dataset: { time: "time-2026-12-30", day: "Dec 30 \u2013 Wed" } };
  for (const [typed, shown] of [["", "\u2013"], ["13:15", "1:15 PM"], ["00:05", "12:05 AM"]]) {
    field.value = typed;
    fire("htmx:afterSettle", event);
    assert.equal(time.textContent, shown);
  }
});

// A quote request: the time picked fills the fields it is booked from.
test("booking a quote request sends the time picked, and a reason only from an Override", () => {
  const { document, fire } = load();
  const fields = { "book-date": {}, "book-time": {}, "book-override_reason": {} };
  let picked = null;
  const form = { querySelector: (selector) => (selector.includes(":checked") ? picked : fields[selector.match(/name="([\w-]+)"/)[1]]) };
  const typed = { "time-2026-12-30": { value: "13:15" }, "reason-2026-12-30": { value: "Their only free day" } };
  document.getElementById = (id) => typed[id] ?? null;
  const send = () => { fire("submit", { target: { closest: (selector) => (selector === "[data-books-time]" ? form : null) } }); return Object.values(fields).map((field) => field.value); };
  assert.deepEqual(send(), [undefined, undefined, undefined]);
  picked = { value: "override-2026-12-30" };
  assert.deepEqual(send(), ["2026-12-30", "13:15", "Their only free day"]);
  picked = { value: "2026-12-30T08:30" };
  assert.deepEqual(send(), ["2026-12-30", "08:30", ""]);
  delete typed["reason-2026-12-30"];
  picked = { value: "override-2026-12-30" };
  assert.deepEqual(send(), ["2026-12-30", "13:15", ""]);
});

// Reprice: typing a price makes it the owner's own, in the way the switch shows.
test("a price typed on Reprice is before or after tax as the switch shows", () => {
  const { fire } = load();
  const parts = { price_in: { value: "before" }, priced: { value: "250.00" }, kept_total: { value: "152.00" } };
  const after = { checked: true };
  const form = { querySelector: (selector) => (selector.includes("price_is") ? after : parts[selector.match(/name="(\w+)"/)[1]]) };
  const target = { name: "price", value: "400", dataset: {}, matches: () => false, closest: (selector) => (selector === "[data-reprice]" ? form : null) };
  fire("input", { target });
  assert.deepEqual([parts.price_in.value, parts.priced.value, parts.kept_total.value], ["after", "", ""]);
  after.checked = false;
  fire("input", { target });
  assert.equal(parts.price_in.value, "before");
});

// Schedule: an alert's link to the calendar flags opens the fold they are in.
test("a link to a part in a closed fold opens it", () => {
  const { context, document, fire } = load();
  const fold = { open: false };
  let scrolled = 0;
  const part = { closest: (selector) => (selector === "details:not([open])" && !fold.open ? fold : null), scrollIntoView: () => { scrolled += 1; } };
  document.getElementById = (id) => (id === "calendar-flags-heading" ? part : null);
  const blank = { target: {} };
  context.window.location = { hash: "" };
  fire("DOMContentLoaded", blank);
  assert.equal(fold.open, false);
  context.window.location.hash = "#calendar-flags-heading";
  fire("DOMContentLoaded", blank);
  assert.deepEqual([fold.open, scrolled], [true, 1]);
});

// Today: the time on site, counted from when they arrived.
test("the time on site counts up", () => {
  const { context, document } = load();
  const part = { dataset: { onSite: new Date(Date.now() - 252 * 60000).toISOString() }, textContent: "" };
  document.querySelectorAll = (selector) => (selector === "[data-on-site]" ? [part] : []);
  context.showTimeOnSite();
  assert.equal(part.textContent, "On site 4 h 12 min");
});

// The job screen: a phone shows one part at a time.
function jobScreen() {
  const loaded = load();
  const { context, document } = loaded;
  const part = (name) => {
    const classes = new Set();
    const made = {
      dataset: { part: name }, scrolled: 0, folds: [], shown: () => classes.has("is-shown"),
      classList: { toggle: (key, on) => (on ? classes.add(key) : classes.delete(key)) },
      querySelectorAll: () => made.folds, scrollIntoView: () => { made.scrolled += 1; },
      closest: (selector) => (selector === "[data-part]" ? made : null),
    };
    return made;
  };
  const parts = { job: part("job"), price: part("price"), texts: part("texts"), log: part("log"), bar: part("job texts log") };
  const links = ["job", "price", "texts", "log"].map((name) => {
    const link = { dataset: { showsPart: name }, current: false, getAttribute: () => `#${name}` };
    link.setAttribute = () => { link.current = true; };
    link.removeAttribute = () => { link.current = false; };
    return link;
  });
  const inside = (name) => {
    const fold = { open: false }, made = { scrolled: 0, scrollIntoView: () => { made.scrolled += 1; } };
    made.fold = fold;
    made.closest = (selector) => (selector === "[data-part]" ? parts[name] : selector === "details:not([open])" && !fold.open ? fold : null);
    return made;
  };
  const ids = { price: parts.price, texts: parts.texts, log: parts.log, times: inside("job"), "take-off": inside("price") };
  const screen = {
    dataset: { parts: "job" }, wrong: null, querySelector: () => screen.wrong,
    querySelectorAll: (selector) => (selector === "[data-part]" ? Object.values(parts) : selector === "[data-shows-part]" ? links : []),
  };
  document.querySelector = (selector) => (selector === "[data-parts]" ? screen : null);
  document.getElementById = (id) => ids[id] ?? null;
  context.window.matchMedia = () => ({ matches: true });
  context.window.location = { hash: "" };
  context.window.history = { replaceState: (state, title, hash) => { context.window.location.hash = hash; } };
  const shown = () => Object.keys(parts).filter((name) => parts[name].shown());
  const open = (hash = "") => { context.window.location.hash = hash; loaded.fire("DOMContentLoaded", { target: {} }); };
  return { ...loaded, parts, links, ids, screen, shown, open, inside };
}

test("a job opens on its first part, or on the part in the address", () => {
  const { open, shown, links, screen, parts } = jobScreen();
  open();
  assert.deepEqual(shown(), ["job", "bar"]);
  for (const [hash, expected] of [["#price", ["price"]], ["#texts", ["texts", "bar"]], ["#log", ["log", "bar"]]]) {
    open(hash);
    assert.deepEqual(shown(), expected);
    assert.equal(screen.dataset.shown, hash.slice(1));
    assert.deepEqual(links.filter((link) => link.current).map((link) => link.dataset.showsPart), [hash.slice(1)]);
  }
  assert.equal(parts.price.scrolled, 0);
  open("#gone");
  assert.deepEqual(shown(), ["job", "bar"]);
});

test("a form that comes back to the part showing knows which it is", () => {
  const { open, document } = jobScreen();
  const field = { value: "" };
  document.querySelectorAll = (selector) => (selector === "[data-shown-part]" ? [field] : []);
  open();
  assert.equal(field.value, "job");
  open("#price");
  assert.equal(field.value, "price");
});

test("the address of a fold opens its part and the fold", () => {
  const { open, shown, ids } = jobScreen();
  open("#times");
  assert.deepEqual([shown(), ids.times.fold.open, ids.times.scrolled], [["job", "bar"], true, 1]);
  open("#take-off");
  assert.deepEqual([shown(), ids["take-off"].fold.open], [["price"], true]);
});

test("an error opens the part and the fold that hold it, over the address", () => {
  const { open, shown, screen, inside } = jobScreen();
  screen.wrong = inside("job");
  open("#price");
  assert.deepEqual([shown(), screen.wrong.fold.open, screen.wrong.scrolled], [["job", "bar"], true, 1]);
});

test("tapping a part shows it and its log, and puts it in the address", () => {
  const { open, shown, links, parts, context, fire } = jobScreen();
  const fold = { open: false };
  parts.log.folds = [fold];
  open();
  let prevented = false;
  const link = links[3];
  link.closest = (selector) => (selector.startsWith("[data-parts] a") ? link : null);
  fire("click", { target: link, preventDefault: () => { prevented = true; } });
  assert.deepEqual([shown(), context.window.location.hash, fold.open, prevented], [["log", "bar"], "#log", true, true]);
});

test("a switch marked to save submits its form", () => {
  const { fire } = load();
  let saved = 0;
  const form = { requestSubmit: () => { saved += 1; }, querySelector: () => null, querySelectorAll: () => [] };
  fire("change", { target: { form, dataset: {}, matches: (selector) => selector === "[data-saves]", closest: () => null } });
  assert.equal(saved, 1);
});

// The same three hooks with the service, condition and crew as chips.
function chipForm(chips, parts = {}) {
  const form = {
    dataset: {},
    querySelector: (selector) => {
      const [, name, rest] = selector.match(/^(?:\w*)\[name="(\w+)"\](.*)$/) ?? [];
      if (!name || selector.startsWith("select")) return null;
      const value = rest.match(/value="(\w+)"/);
      return (chips[name] ?? []).find((chip) => (value ? chip.value === value[1] : rest === ":checked" ? chip.checked : true)) ?? null;
    },
    querySelectorAll: (selector) => (selector === "[data-follows-service] input" ? chips.crew_size : parts[selector.match(/data-shows-with="([\w-]+)"/)?.[1]] ?? []),
  };
  return form;
}
const chip = (value, dataset = {}, checked = false) => ({ value, dataset, checked, disabled: false });

test("another service chip leaves the crew chips out so its default comes back", () => {
  const { fire } = load();
  const crew = [chip("1", {}, true), chip("2")];
  const form = chipForm({ crew_size: crew });
  fire("change", { target: { form, dataset: {}, matches: (selector) => selector === 'input[name="service"]', closest: () => null } });
  assert.deepEqual(crew.map((one) => one.disabled), [true, true]);
});

test("a service chip on the booking picks its crew and shows what it needs", () => {
  const { fire } = load();
  const crew = [chip("1", {}, true), chip("2")];
  const full = chip("7", { takesLevel: "1", defaultCrew: "1" }), monthly = chip("9", { defaultCrew: "2", repeats: "1" });
  const levels = [chip("1", {}, true), chip("3", { byQuote: "1" })];
  const parts = { condition: [{}], "hand-price": [{}], repeat: [{}] };
  const form = chipForm({ service: [full, monthly], condition_level: levels, crew_size: crew }, parts);
  const pick = (one, name) => fire("change", { target: Object.assign(one, { form, matches: (selector) => selector === `input[name="${name}"]`,
    closest: (selector) => (selector === "[data-booking-form]" ? form : null) }) });
  const shown = () => Object.fromEntries(Object.entries(parts).map(([name, [part]]) => [name, !part.hidden]));
  monthly.checked = true;
  pick(monthly, "service");
  assert.equal(crew[1].checked, true);
  assert.deepEqual(shown(), { condition: false, "hand-price": false, repeat: true });
  monthly.checked = false; full.checked = true; levels[0].checked = false; levels[1].checked = true;
  pick(full, "service");
  assert.deepEqual(shown(), { condition: true, "hand-price": true, repeat: false });
  assert.equal(parts.repeat[0].disabled, true);
});

test("a booked job with a custom price keeps its price fields on a service with no level", () => {
  const { fire } = load();
  const van = chip("7", {}, true), other = chip("8");
  const parts = { condition: [{}], "hand-price": [{}] };
  const form = chipForm({ service: [van, other], condition_level: [chip("1", {}, true)], crew_size: [] }, parts);
  form.dataset.customService = "7";
  const pick = (one) => fire("change", { target: Object.assign(one, { form, matches: (selector) => selector === 'input[name="service"]',
    closest: (selector) => (selector === "[data-booking-form]" ? form : null) }) });
  pick(van);
  assert.deepEqual([parts.condition[0].hidden, parts["hand-price"][0].hidden], [true, false]);
  van.checked = false; other.checked = true;
  pick(other);
  assert.equal(parts["hand-price"][0].hidden, true);
});

// Closed days (decision 0197): the sentence under Reason for customers.
function closedDay(values) {
  const line = { textContent: "" };
  const fields = { date: { value: "" }, last_date: { value: "" }, customer_note: { value: "" }, repeats_yearly: { checked: false } };
  for (const [name, value] of Object.entries(values)) Object.assign(fields[name], name === "repeats_yearly" ? { checked: value } : { value });
  const box = { querySelector: (selector) => (selector === "[data-closed-sentence]" ? line : fields[selector.match(/^\[name="(\w+)"\]$/)[1]]) };
  return { box, fields, line };
}

test("a closed day's sentence is the website's, for one day, a range and no reason", () => {
  const { context } = load();
  for (const [first, last, note, words] of [
    ["2027-01-01", "", "New Year’s Day", "We will be closed on Friday, January 1 for New Year’s Day."],
    ["2026-12-24", "2026-12-26", "Christmas", "We will be closed Thursday, December 24 through Saturday, December 26 for Christmas."],
    ["2026-12-24", "2026-12-24", "Closed for Christmas.", "We will be closed on Thursday, December 24 for Christmas."],
    ["2026-12-30", "2027-01-02", "a family trip", "We will be closed Wednesday, December 30 through Saturday, January 2 for a family trip."],
    ["2026-12-24", "", "  ", ""],
    ["2026-12-24", "", "Closed for", ""],
  ]) {
    const { box, line } = closedDay({ date: first, last_date: last, customer_note: note });
    context.showClosedSentence(box, "2026-12-01");
    assert.equal(line.textContent, words);
    assert.equal(noteSentence(first, last || first, note), words);
  }
});

test("a yearly closed day's sentence is for the next time it comes", () => {
  const { context } = load();
  const shown = (today, values) => {
    const { box, line } = closedDay({ repeats_yearly: true, ...values });
    context.showClosedSentence(box, today);
    return line.textContent;
  };
  const newYear = { date: "2025-12-31", last_date: "2026-01-01", customer_note: "New Year’s" };
  assert.equal(shown("2025-12-01", newYear), "We will be closed Wednesday, December 31 through Thursday, January 1 for New Year’s.");
  assert.equal(shown("2027-01-01", newYear), "We will be closed Thursday, December 31 through Friday, January 1 for New Year’s.");
  assert.equal(shown("2027-01-02", newYear), "We will be closed Friday, December 31 through Saturday, January 1 for New Year’s.");
  assert.equal(shown("2028-03-01", { date: "2028-02-29", customer_note: "inventory" }), "We will be closed on Wednesday, February 28 for inventory.");
});

test("the sentence follows what is typed, and waits for a date and a last day after it", () => {
  const { fire } = load();
  const { box, fields, line } = closedDay({ customer_note: "Christmas" });
  const typed = () => fire("input", { target: { value: "", dataset: {}, matches: () => false, closest: (selector) => (selector === ".closed-day" ? box : null) } });
  typed();
  assert.equal(line.textContent, "");
  fields.date.value = "2035-12-24";
  typed();
  assert.equal(line.textContent, "We will be closed on Monday, December 24 for Christmas.");
  fields.last_date.value = "2035-12-20";
  typed();
  assert.equal(line.textContent, "");
});
