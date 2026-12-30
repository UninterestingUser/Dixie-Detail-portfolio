// The sentence of a closure's note (ClosedNotes.astro) and the date it starts
// to show, worked out when the site is built, so the browser only compares
// dates. The control app shows the same sentence as the reason is typed
// (app.js); tools/test-app-js.mjs checks the two agree.

import { addDays, isoDate, localDate, longDate } from "../scripts/booking/time.js";

export const NOTE_DAYS_BEFORE = 14;

// The first date a note shows: 14 days before the closure's first day.
export function noteFrom(first) {
  return isoDate(addDays(localDate(first), -NOTE_DAYS_BEFORE));
}

// "We will be closed on Friday, January 1 for New Year's Day.", or "We will be
// closed Thursday, December 24 through Saturday, December 26 for Christmas."
// (decision 0197). Empty without a reason. A reason saved as "Closed for
// Christmas", before the sentence was the site's, loses its start.
export function noteSentence(first, last, note) {
  const reason = note.trim().replace(/^closed for(\s+|$)/i, "").replace(/[\s.]+$/, "");
  if (!reason) return "";
  const dates = first === last ? `on ${longDate(first)}` : `${longDate(first)} through ${longDate(last)}`;
  return `We will be closed ${dates} for ${reason}.`;
}
