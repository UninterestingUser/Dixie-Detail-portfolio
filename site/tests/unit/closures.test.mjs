// A closure's note: the date it starts to show, and its sentence.
import assert from "node:assert/strict";
import { test } from "node:test";
import { noteFrom, noteSentence } from "../../src/lib/closures.js";

test("a note starts 14 days before the first day, across a month, a year and a clock change", () => {
  assert.equal(noteFrom("2027-12-24"), "2027-12-10");
  assert.equal(noteFrom("2028-01-01"), "2027-12-18");
  assert.equal(noteFrom("2028-03-13"), "2028-02-28");
  assert.equal(noteFrom("2027-03-20"), "2027-03-06");
});

test("the sentence names one day with on, and a range with through", () => {
  assert.equal(noteSentence("2027-01-01", "2027-01-01", "New Year’s Day"), "We will be closed on Friday, January 1 for New Year’s Day.");
  assert.equal(noteSentence("2026-12-24", "2026-12-26", "Christmas"), "We will be closed Thursday, December 24 through Saturday, December 26 for Christmas.");
});

test("a yearly closure's sentence has each year's own weekday", () => {
  assert.equal(noteSentence("2027-12-25", "2027-12-25", "Christmas"), "We will be closed on Saturday, December 25 for Christmas.");
  assert.equal(noteSentence("2028-12-25", "2028-12-25", "Christmas"), "We will be closed on Monday, December 25 for Christmas.");
});

test("a note saved as a phrase keeps only its reason, and no reason is no sentence", () => {
  assert.equal(noteSentence("2027-12-24", "2027-12-24", "Closed for Christmas."), "We will be closed on Friday, December 24 for Christmas.");
  for (const nothing of ["", "  ", "Closed for "]) assert.equal(noteSentence("2027-12-24", "2027-12-24", nothing), "");
});
