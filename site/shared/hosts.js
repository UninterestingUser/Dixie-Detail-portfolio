// Which address answers how (docs/reference/website-and-seo.md, decision
// 0160). One Cloudflare Pages deployment answers on several hosts:
//
// - dixiedetail.com, the canonical site: served as built, indexable.
// - www.dixiedetail.com: a permanent redirect to the same path on
//   https://dixiedetail.com.
// - every other host, such as dixie-detail.pages.dev and the preview
//   builds' <id>.dixie-detail.pages.dev: served with X-Robots-Tag noindex
//   on every response, and a robots.txt that disallows everything, so a
//   staging or preview address never competes in search.
//
// functions/_middleware.js applies this to every request; the unit tests
// check it (tests/unit/hosts.test.mjs).

export const CANONICAL_HOST = "dixiedetail.com";
export const CANONICAL_ORIGIN = `https://${CANONICAL_HOST}`;
export const WWW_HOST = `www.${CANONICAL_HOST}`;
export const NOINDEX = "noindex, nofollow";
export const STAGING_ROBOTS = "# Not the canonical address: nothing here is to be indexed.\nUser-agent: *\nDisallow: /\n";

// What to do with a request for this URL: { redirect } to send a 301 there,
// { robots } to answer robots.txt with that text, { noindex: true } to serve
// it with the noindex header, or { serve: true } to serve it as built.
export function route(url) {
  const { hostname, pathname, search } = new URL(url);
  const host = hostname.toLowerCase();
  if (host === WWW_HOST) return { redirect: `${CANONICAL_ORIGIN}${pathname}${search}` };
  if (host === CANONICAL_HOST) return { serve: true };
  if (pathname === "/robots.txt") return { robots: STAGING_ROBOTS };
  return { noindex: true };
}
