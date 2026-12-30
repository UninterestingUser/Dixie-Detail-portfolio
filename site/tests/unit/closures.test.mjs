// A closure's note: the date it starts to show, and its dates in words.
import assert from "node:assert/strict";
import { test } from "node:test";
import { noteDates, noteFrom } from "../../src/lib/closures.js";

test("a note starts 14 days before the first day, across a month, a year and a clock change", () => {
  assert.equal(noteFrom("2027-12-24"), "2027-12-10");
  assert.equal(noteFrom("2028-01-01"), "2027-12-18");
  assert.equal(noteFrom("2028-03-13"), "2028-02-28");
  assert.equal(noteFrom("2027-03-20"), "2027-03-06");
});

test("a note says its one date, or its first and last", () => {
  assert.equal(noteDates("2027-12-24", "2027-12-24"), "Friday, December 24");
  assert.equal(noteDates("2027-12-24", "2027-12-26"), "Friday, December 24 to Sunday, December 26");
});
