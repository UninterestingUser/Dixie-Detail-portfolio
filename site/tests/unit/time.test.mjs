// The time on site on the estimate card and the phone's price bar: hours and
// minutes, never decimals, to the nearest 15 minutes.
import assert from "node:assert/strict";
import { test } from "node:test";
import { hoursText, onSiteText } from "../../src/scripts/booking/time.js";

const TIMES = [[45, "45 min"], [60, "1 hour"], [90, "1 hour 30 min"], [420, "7 hours"], [450, "7 hours 30 min"]];

test("the estimate card says about how long, in hours and minutes", () => {
  for (const [minutes, text] of TIMES) assert.equal(hoursText(minutes, false), `About ${text} on site`);
});

test("the phone's bar says the same without About", () => {
  for (const [minutes, text] of TIMES) assert.equal(onSiteText(minutes, false), `${text} on site`);
});

test("times still round to 15 minutes", () => {
  assert.equal(hoursText(443, false), "About 7 hours 30 min on site");
  assert.equal(hoursText(474, false), "About 8 hours on site");
});

test("a full day says so, and no time says nothing", () => {
  for (const text of [hoursText, onSiteText]) {
    assert.equal(text(540, true), "Full day");
    assert.equal(text(null, false), "");
    assert.equal(text(undefined, false), "");
  }
});
