// Times, not money: minutes on site as hours and minutes, and dates. The only
// file in this folder that does arithmetic, and it never touches a price.

// The time on site for the phone's price bar: "7 hours 30 min on site", to
// the nearest 15 minutes and never as a decimal, in the words of
// core.scheduling.format_minutes.
export function onSiteText(minutes, fullDay) {
  if (fullDay) return "Full day";
  if (minutes == null) return "";
  const rounded = Math.round(minutes / 15) * 15;
  const hours = Math.floor(rounded / 60);
  const rest = rounded % 60;
  const parts = [];
  if (hours) parts.push(`${hours} hour${hours === 1 ? "" : "s"}`);
  if (rest || !hours) parts.push(`${rest} min`);
  return `${parts.join(" ")} on site`;
}

// The same for the estimate card: "About 7 hours 30 min on site".
export function hoursText(minutes, fullDay) {
  const text = onSiteText(minutes, fullDay);
  return text && !fullDay ? `About ${text}` : text;
}

// "2026-11-20" as a date at noon, so no time zone shifts the day.
export function localDate(text) {
  return new Date(`${text}T12:00:00`);
}

export function isoDate(date) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export function addDays(date, days) {
  const next = new Date(date);
  next.setDate(next.getDate() + days);
  return next;
}

// The same date that many months ahead, or the month's last day when it is
// shorter: Jan 31 plus 1 month is Feb 28 (scheduling.models.add_months).
export function addMonths(date, months) {
  const first = new Date(date.getFullYear(), date.getMonth() + months, 1, 12);
  const last = new Date(first.getFullYear(), first.getMonth() + 1, 0, 12).getDate();
  return new Date(first.getFullYear(), first.getMonth(), Math.min(date.getDate(), last), 12);
}

// The first and last dates the booking policies allow from now
// (decision 0158): the lead time in hours or days, the scheduling window in
// days or months, as isoDate strings.
export function bookableDates(now, lead, window) {
  const leadCount = lead.amount;
  const windowCount = window.amount;
  const first = lead.unit === "hours" ? new Date(now.getTime() + leadCount * 3600 * 1000) : addDays(now, leadCount);
  const last = window.unit === "months" ? addMonths(now, windowCount) : addDays(now, windowCount);
  return { min: isoDate(first), max: isoDate(last) };
}

// Every half hour from open to latest, as "08:00" strings: the first job's
// start times (scheduling.models.half_hours).
export function halfHours(open, latest) {
  const minutes = (text) => Number(text.slice(0, 2)) * 60 + Number(text.slice(3, 5)); // not money: an "08:30" clock time
  const pad = (n) => String(n).padStart(2, "0");
  const times = [];
  for (let at = minutes(open); at <= minutes(latest); at += 30) times.push(`${pad(Math.floor(at / 60))}:${pad(at % 60)}`);
  return times;
}

export function monthStart(date, months = 0) {
  return new Date(date.getFullYear(), date.getMonth() + months, 1, 12);
}

export const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
export const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

export function longDate(text) {
  const date = localDate(text);
  return `${WEEKDAYS[date.getDay()]}, ${MONTHS[date.getMonth()]} ${date.getDate()}`;
}

// "08:30" as "8:30 AM".
export function clock(text) {
  const [hour, minute] = text.split(":").map(Number);
  return `${((hour + 11) % 12) + 1}:${String(minute).padStart(2, "0")} ${hour < 12 ? "AM" : "PM"}`;
}

// A date and "08:30" as an ISO moment with the browser's offset for that
// day. Customers book in Eastern time; the server stores UTC.
export function moment(dateText, timeText) {
  const date = new Date(`${dateText}T${timeText}:00`);
  const offset = -date.getTimezoneOffset();
  const sign = offset >= 0 ? "+" : "-";
  const pad = (n) => String(Math.floor(Math.abs(n))).padStart(2, "0");
  return `${dateText}T${timeText}:00${sign}${pad(offset / 60)}:${pad(offset % 60)}`;
}
