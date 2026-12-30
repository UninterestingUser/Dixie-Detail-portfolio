// Address suggestions wherever the control app types a customer's address:
// the address screens (decision 0168), Price & book, New customer (0180) and
// a booking (0198),
// ported from the website's booking form (site/src/scripts/booking/places.js):
// Google Places Autocomplete (New) through its web service, with the control
// app's own browser key, US addresses only, biased to the service area, and
// one session token for the typing and the server's lookup, so the
// suggestions before a pick are not billed. Picking one sends only its
// place ID and the token to the server, which looks the place up itself and
// fills in the form. When Google fails, such as once the day's cap is used
// up, the street stays a plain box and the address is typed as before.
// Price & book asks only for the street and ZIP code, and its form comes back
// after each choice (htmx), so a form is set up again as it arrives; with
// data-places-send, a pick is sent on as a choice too.
(() => {
let down = false;
function setUp(form) {
  const input = form.querySelector("#id_line1, #id_address-line1, #id_street");
  if (!input || input.dataset.placesOn) return;
  input.dataset.placesOn = "1";
  // New customer and a booking have other fields too, so theirs start with "address-".
  const FIELDS = { line1: "#id_line1, #id_address-line1, #id_street", line2: "#id_line2, #id_address-line2", city: "#id_city, #id_address-city",
    state: "#id_state, #id_address-state", zip_code: "#id_zip_code, #id_address-zip_code, #id_zip" };
  const status = form.querySelector("[data-places-status]");
  const placeField = form.querySelector('input[name="place_id"], input[name="address-place_id"]');
  const AUTOCOMPLETE = "https://places.googleapis.com/v1/places:autocomplete";
  // Calhoun, between Cleveland and Athens: the middle of the service area.
  const BIAS = { circle: { center: { latitude: 35.297, longitude: -84.749 }, radius: 50000 } };
  const TYPES = ["street_address", "premise", "subpremise", "route"];
  const DOWN = "Address suggestions are unavailable right now. Type the address.";

  function uuid() {
    if (crypto.randomUUID) return crypto.randomUUID();
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    const hex = [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("");
    return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
  }
  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    Object.entries(attrs).forEach(([name, value]) => node.setAttribute(name, value));
    node.append(...children);
    return node;
  }
  const say = (text) => { if (status) status.textContent = text; };

  const id = input.id;
  const list = el("ul", { id: `${id}-list`, role: "listbox", "aria-label": "Address suggestions" });
  const box = el("div", { class: "suggestions" }, list, el("p", { class: "by" }, "Suggestions by Google"));
  box.hidden = true;
  const combo = el("div", { class: "combo" });
  input.replaceWith(combo);
  combo.append(input, box);
  Object.entries({ role: "combobox", "aria-autocomplete": "list", "aria-expanded": "false", "aria-controls": `${id}-list`, autocomplete: "off" })
    .forEach(([name, value]) => input.setAttribute(name, value));

  let session = uuid();
  let items = [];
  let active = -1;
  let timer;
  let asked = 0;

  const close = () => {
    box.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    active = -1;
  };
  const goDown = () => {
    down = true;
    close();
    say(DOWN);
  };
  const show = () => {
    list.replaceChildren(...items.map((item, index) => {
      const option = el("li", { id: `${id}-option-${index}`, role: "option", "aria-selected": index === active ? "true" : "false" },
        el("span", {}, item.main), el("span", { class: "sub" }, item.sub));
      option.addEventListener("mousedown", (event) => { event.preventDefault(); pick(index); });
      return option;
    }));
    if (!items.length) list.append(el("li", { role: "option", "aria-disabled": "true" }, "No matching address found. Type it in full."));
    box.hidden = false;
    input.setAttribute("aria-expanded", "true");
    if (active >= 0) input.setAttribute("aria-activedescendant", `${id}-option-${active}`);
  };

  async function pick(index) {
    const item = items[index];
    if (!item) return;
    input.value = item.main;
    close();
    const token = session;
    session = uuid();
    say("Looking the address up…");
    const body = new FormData();
    body.append("place_id", item.placeId);
    body.append("session_token", token);
    // Price & book's form is sent in its address, so it has no token field.
    const csrf = form.querySelector('input[name="csrfmiddlewaretoken"]') || { value: form.dataset.placesToken };
    let response;
    try {
      response = await fetch(form.dataset.placesPick, { method: "POST", body, headers: { "X-CSRFToken": csrf.value || "" }, credentials: "same-origin" });
    } catch {
      return goDown();
    }
    const answer = await response.json().catch(() => ({}));
    if (!response.ok) {
      if (answer.down || response.status >= 500) return goDown();
      return say(answer.error || "That suggestion could not be used. Type the address.");
    }
    for (const [name, selector] of Object.entries(FIELDS)) {
      const field = form.querySelector(selector);
      if (field) field.value = answer[name] || "";
    }
    if (placeField) placeField.value = answer.place_id;
    if ("placesSend" in form.dataset) {
      say(answer.summary);
      input.dispatchEvent(new Event("change", { bubbles: true }));
      return;
    }
    say(`From Google: ${answer.summary} Saving keeps it verified.`);
  }

  async function suggest(text) {
    const mine = ++asked;
    let response;
    try {
      response = await fetch(AUTOCOMPLETE, {
        method: "POST",
        headers: {
          "Content-Type": "application/json", "X-Goog-Api-Key": form.dataset.placesKey,
          "X-Goog-FieldMask": "suggestions.placePrediction.placeId,suggestions.placePrediction.text,suggestions.placePrediction.structuredFormat",
        },
        body: JSON.stringify({ input: text, sessionToken: session, includedRegionCodes: ["us"], locationBias: BIAS, includedPrimaryTypes: TYPES }),
      });
    } catch {
      return goDown();
    }
    if (!response.ok) return goDown();
    const answer = await response.json().catch(() => ({}));
    if (mine !== asked || down) return;
    items = (answer.suggestions || []).filter((s) => s.placePrediction).slice(0, 5).map(({ placePrediction: p }) => ({
      placeId: p.placeId,
      main: (p.structuredFormat && p.structuredFormat.mainText && p.structuredFormat.mainText.text) || (p.text && p.text.text) || "",
      sub: (p.structuredFormat && p.structuredFormat.secondaryText && p.structuredFormat.secondaryText.text) || "",
    }));
    active = -1;
    show();
  }

  // Changing the street, city, state or ZIP code after a pick makes it a
  // typed address again; the server checks this too.
  form.addEventListener("input", (event) => {
    if (event.target.matches([FIELDS.line1, FIELDS.city, FIELDS.state, FIELDS.zip_code].join(", ")) && placeField && placeField.value) {
      placeField.value = "";
      say("");
    }
  });
  input.addEventListener("input", () => {
    clearTimeout(timer);
    const text = input.value.trim();
    if (down || text.length < 3) return close();
    timer = setTimeout(() => suggest(text), 250);
  });
  input.addEventListener("keydown", (event) => {
    if (box.hidden) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      active = items.length ? (active + step + items.length) % items.length : -1;
      show();
    } else if (event.key === "Enter" && active >= 0) {
      event.preventDefault();
      pick(active);
    } else if (event.key === "Escape") {
      close();
    }
  });
  input.addEventListener("blur", () => setTimeout(close, 150));
}
const setUpAll = () => document.querySelectorAll("form[data-places]").forEach(setUp);
setUpAll();
document.addEventListener("htmx:afterSettle", setUpAll);
})();
