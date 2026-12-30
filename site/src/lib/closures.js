// The dates of a closure's note (ClosedNotes.astro), worked out when the site
// is built, so the browser only compares dates.

import { addDays, isoDate, localDate, longDate } from "../scripts/booking/time.js";

export const NOTE_DAYS_BEFORE = 14;

// The first date a note shows: 14 days before the closure's first day.
export function noteFrom(first) {
  return isoDate(addDays(localDate(first), -NOTE_DAYS_BEFORE));
}

// "Friday, December 24", or "Friday, December 24 to Sunday, December 26".
export function noteDates(first, last) {
  return first === last ? longDate(first) : `${longDate(first)} to ${longDate(last)}`;
}
