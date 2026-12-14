// The offline "request a time" form's dates and times: the launch values in
// data/booking-rules.yaml (decision 0158), the first job's start times every
// half hour from open to latest start and the lead time in hours or days,
// and the website scheduling window in days or months, which the build reads
// from the API (decision 0172).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { addMonths, bookableDates, halfHours, isoDate } from "../../src/scripts/booking/time.js";

test("start times are every half hour from open to latest start", () => {
  assert.deepEqual(halfHours("08:00", "09:00"), ["08:00", "08:30", "09:00"]);
  assert.deepEqual(halfHours("08:00", "10:00"), ["08:00", "08:30", "09:00", "09:30", "10:00"]);
  assert.deepEqual(halfHours("08:00", "08:00"), ["08:00"]);
});

test("the launch values keep today's start times", () => {
  const rules = readFileSync(new URL("../../../data/booking-rules.yaml", import.meta.url), "utf8");
  for (const day of ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]) {
    assert.match(rules, new RegExp(`  ${day}: \\{open: "08:00", close: "18:00", latest_start: "09:00"\\}`));
  }
  assert.doesNotMatch(rules, /\n  Sunday:/);
});

test("a lead time in days counts calendar days, in hours from now", () => {
  const now = new Date(2026, 11, 3, 15, 0);
  assert.equal(bookableDates(now, { amount: 2, unit: "days" }, { amount: 90, unit: "days" }).min, "2026-12-05");
  assert.equal(bookableDates(now, { amount: 10, unit: "hours" }, { amount: 90, unit: "days" }).min, "2026-12-04");
  assert.equal(bookableDates(now, { amount: 8, unit: "hours" }, { amount: 90, unit: "days" }).min, "2026-12-03");
});

test("a scheduling window in months is the same date that many months ahead", () => {
  const now = new Date(2026, 11, 3, 15, 0);
  assert.equal(bookableDates(now, { amount: 2, unit: "days" }, { amount: 3, unit: "months" }).max, "2027-03-03");
  assert.equal(bookableDates(now, { amount: 2, unit: "days" }, { amount: 90, unit: "days" }).max, "2027-03-03");
  assert.equal(isoDate(addMonths(new Date(2027, 0, 31, 12), 1)), "2027-02-28");
  assert.equal(isoDate(addMonths(new Date(2027, 10, 30, 12), 3)), "2028-02-29");
});
