// Tests the control app's script (app/control/static/control/app.js) in
// node, with a stand-in page: phone fields format as you type, to
// (###) ###-####, the cursor staying after the same digit, and picking a
// service preselects its default crew (on the booking screen) or leaves the
// crew out so the server picks it (on Check availability), and a business
// hours day switches between Open and Closed (Scheduling settings), and a
// record's Current switch reads Current or Previous (customer page). Needs node; no
// browser, no network.
// Run by tools/run-tests.sh, or on its own:  node tools/test-app-js.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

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

test("a business hours day switches between Open and Closed, graying out its times", () => {
  const { fire } = load();
  const classes = new Set();
  const state = { textContent: "Open" };
  const selects = [{ disabled: false }, { disabled: false }, { disabled: false }];
  const box = {
    classList: { toggle: (name, on) => (on ? classes.add(name) : classes.delete(name)) },
    querySelector: (selector) => (selector === "[data-day-state]" ? state : null),
    querySelectorAll: (selector) => (selector === "select" ? selects : []),
  };
  const toggle = {
    checked: false, form: null,
    matches: (selector) => selector === "[data-day-toggle]",
    closest: (selector) => (selector === "[data-day-hours]" ? box : null),
  };
  fire("change", { target: toggle });
  assert.equal(state.textContent, "Closed");
  assert.ok(classes.has("is-closed"));
  assert.ok(selects.every((select) => select.disabled));
  toggle.checked = true;
  fire("change", { target: toggle });
  assert.equal(state.textContent, "Open");
  assert.ok(!classes.has("is-closed"));
  assert.ok(selects.every((select) => !select.disabled));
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
