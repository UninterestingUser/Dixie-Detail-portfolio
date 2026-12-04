// Cloudflare Pages redirects (dist/_redirects), written at build time:
//
// - each old category page, such as /services/detailing/, goes permanently
//   to its section of the one services page, /services/#detail, from
//   old_pages in data/site-content.yaml; both spellings, with and without
//   the final slash, are listed;
// - each old WordPress address that isn't a page any more, such as a feed
//   or WordPress's own sitemap, goes to the closest page, from
//   old_addresses in data/site-pages.yaml (decision 0160).
//
// A rule's from may use Pages' placeholders: :name for one path segment,
// * for the rest of the path (:splat in the target).

export function redirectLines(sections, oldAddresses = []) {
  const lines = ["# Made at build time from data/site-content.yaml and data/site-pages.yaml (src/lib/redirects.js)."];
  for (const section of sections) {
    for (const slug of section.old_pages || []) {
      for (const from of [`/services/${slug}/`, `/services/${slug}`]) lines.push(`${from} /services/#${section.anchor} 301`);
    }
  }
  for (const { from, to } of oldAddresses) lines.push(`${from} ${to} 301`);
  return lines.join("\n") + "\n";
}

// [from, to, status] rules from a _redirects file's text.
export function parseRedirects(text) {
  return text.split("\n").map((line) => line.trim()).filter((line) => line && !line.startsWith("#"))
    .map((line) => line.split(/\s+/)).map(([from, to, status]) => [from, to, Number(status || 302)]); // not money: an HTTP status
}

function pattern(from) {
  const names = [];
  const source = from.split(/(:[a-z]+|\*)/i).map((part) => {
    if (part === "*") { names.push("splat"); return "(.*)"; }
    if (/^:[a-z]+$/i.test(part)) { names.push(part.slice(1)); return "([^/]+)"; }
    return part.replace(/[.+?^${}()|[\]\\]/g, "\\$&");
  }).join("");
  return { regex: new RegExp(`^${source}$`), names };
}

// Where Pages sends this path, as { to, status }, or null when no rule
// matches: the first matching rule wins, with its placeholders filled in.
export function resolveRedirect(rules, pathname) {
  for (const [from, to, status] of rules) {
    const { regex, names } = pattern(from);
    const found = pathname.match(regex);
    if (!found) continue;
    const values = Object.fromEntries(names.map((name, index) => [name, found[index + 1]]));
    return { to: to.replace(/:([a-z]+)/gi, (whole, name) => values[name] ?? whole), status };
  }
  return null;
}
