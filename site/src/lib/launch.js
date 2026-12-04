// The launch date (LAUNCH_DATE, a build setting): the effective date of the
// Privacy Policy and the Text Message Terms (decision 0160). Set on
// Cloudflare Pages on launch day, as YYYY-MM-DD; until then the pages say
// they take effect the day the new site goes live. A value that isn't a
// real date stops the build.

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
export const NOT_SET = "Effective [the day the new site goes live]";

// The date as written on the pages, such as "December 10, 2026", or null
// when LAUNCH_DATE is unset. Throws on a value that isn't a date.
export function launchDate(env = process.env) {
  const text = String(env.LAUNCH_DATE ?? "").trim();
  if (!text) return null;
  const found = text.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  const date = found && new Date(Date.UTC(+found[1], +found[2] - 1, +found[3])); // not money: a calendar date
  if (!date || date.getUTCFullYear() !== +found[1] || date.getUTCMonth() !== +found[2] - 1 || date.getUTCDate() !== +found[3]) {
    throw new Error(`LAUNCH_DATE is ${JSON.stringify(text)}: give the launch day as YYYY-MM-DD, such as 2026-12-10.`);
  }
  return `${MONTHS[date.getUTCMonth()]} ${date.getUTCDate()}, ${date.getUTCFullYear()}`;
}

// The effective line for the policy pages.
export function effectiveText(env = process.env) {
  const date = launchDate(env);
  return date ? `Effective ${date}` : NOT_SET;
}
