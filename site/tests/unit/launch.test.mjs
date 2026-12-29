// Launch readiness on the website (decision 0160): which address answers
// how (shared/hosts.js), the redirects from every old WordPress address
// (src/lib/redirects.js), the sitemap (src/lib/sitemap.js) and the launch
// date on the policy pages (src/lib/launch.js).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { parse } from "yaml";
import { NOINDEX, STAGING_ROBOTS, route } from "../../shared/hosts.js";
import { parseRedirects, redirectLines, resolveRedirect } from "../../src/lib/redirects.js";
import { publicPaths, sitemapXml } from "../../src/lib/sitemap.js";
import { NOT_SET, effectiveText, launchDate } from "../../src/lib/launch.js";

const data = (name) => parse(readFileSync(new URL(`../../../data/${name}`, import.meta.url), "utf8"));
const sitePages = data("site-pages.yaml");
const content = data("site-content.yaml");
const rules = parseRedirects(redirectLines(content.sections, sitePages.old_addresses));
const paths = publicPaths(sitePages);

test("dixiedetail.com is served as built, open to search", () => {
  assert.deepEqual(route("https://dixiedetail.com/about/"), { serve: true });
  assert.deepEqual(route("https://dixiedetail.com/robots.txt"), { serve: true });
});

test("www redirects permanently to the same path and query on https://dixiedetail.com", () => {
  assert.deepEqual(route("https://www.dixiedetail.com/services/?a=1"), { redirect: "https://dixiedetail.com/services/?a=1" });
  assert.deepEqual(route("http://WWW.dixiedetail.com/"), { redirect: "https://dixiedetail.com/" });
});

test("the pages.dev address and preview builds stay noindex, with a robots.txt that disallows everything", () => {
  for (const host of ["dixie-detail.pages.dev", "3f2a1b9c.dixie-detail.pages.dev", "main.dixie-detail.pages.dev", "127.0.0.1:4321"]) {
    assert.deepEqual(route(`https://${host}/about/`), { noindex: true }, host);
    assert.deepEqual(route(`https://${host}/robots.txt`), { robots: STAGING_ROBOTS }, host);
  }
  assert.match(STAGING_ROBOTS, /^User-agent: \*\nDisallow: \/$/m);
  assert.equal(NOINDEX, "noindex, nofollow");
});

test("the canonical robots.txt allows search and names the sitemap", () => {
  const robots = readFileSync(new URL("../../public/robots.txt", import.meta.url), "utf8");
  assert.match(robots, /^User-agent: \*\nAllow: \/$/m);
  assert.match(robots, /^Sitemap: https:\/\/dixiedetail\.com\/sitemap\.xml$/m);
  assert.doesNotMatch(robots, /Disallow/);
  const headers = readFileSync(new URL("../../public/_headers", import.meta.url), "utf8");
  assert.doesNotMatch(headers.replace(/^#.*$/gm, ""), /X-Robots-Tag/);
});

test("the sitemap lists every public page, the city pages included, on https://dixiedetail.com", () => {
  const xml = sitemapXml(paths);
  for (const path of ["/", "/services/", "/book/", "/faq/", "/privacy-policy/", "/sms-terms/",
    "/cleveland-tn-mobile-detailing/", "/athens-tn-mobile-detailing/", "/chattanooga-tn-mobile-detailing/"]) {
    assert.ok(xml.includes(`<loc>https://dixiedetail.com${path}</loc>`), path);
  }
  assert.equal((xml.match(/<loc>/g) || []).length, paths.length);
  assert.equal(new Set(paths).size, paths.length);
});

// The page behind the job sign's QR code (owner, 2026-12-28): its address is
// printed on the sign, and it is kept out of the sitemap.
test("/drive-by/ is not in the sitemap, and no redirect takes its address", () => {
  assert.equal(sitePages.drive_by.path, "/drive-by/");
  assert.ok(!paths.includes("/drive-by/"));
  assert.doesNotMatch(sitemapXml(paths), /drive-by/);
  for (const path of ["/drive-by/", "/drive-by"]) assert.equal(resolveRedirect(rules, path), null, path);
});

test("every page of the WordPress sitemap keeps its address: a page, not a redirect", () => {
  assert.equal(sitePages.wordpress_pages.length, 10);
  for (const path of sitePages.wordpress_pages) {
    assert.ok(paths.includes(path), `${path} is a page of the new site`);
    assert.equal(resolveRedirect(rules, path), null, `${path} is not redirected`);
  }
});

// Each old address, a real example of it, and where it must land.
const OLD = [
  ["/services/detailing/", "/services/#detail"], ["/services/detailing", "/services/#detail"],
  ["/services/motorcycle-detail/", "/services/#detail"], ["/services/paint-correction/", "/services/#correction"],
  ["/services/headlight-restoration/", "/services/#headlight"], ["/services/shampoo-and-extraction/", "/services/#extraction"],
  ["/feed/", "/"], ["/feed", "/"], ["/comments/feed/", "/"], ["/comments/feed", "/"],
  ["/about/feed/", "/about/"], ["/cleveland-tn-mobile-detailing/feed/", "/cleveland-tn-mobile-detailing/"], ["/services/feed", "/services/"],
  ["/sitemap_index.xml", "/sitemap.xml"], ["/page-sitemap.xml", "/sitemap.xml"], ["/wp-sitemap.xml", "/sitemap.xml"],
  ["/wp-login.php", "/"], ["/wp-admin", "/"], ["/wp-admin/", "/"], ["/wp-admin/edit.php", "/"],
];

test("every old WordPress address redirects permanently to the closest page", () => {
  for (const [from, to] of OLD) assert.deepEqual(resolveRedirect(rules, from), { to, status: 301 }, from);
});

test("every redirect lands on a page that exists, or the sitemap", () => {
  const targets = [...paths, "/sitemap.xml"];
  for (const [from, to] of rules) {
    if (to.includes(":")) continue; // A placeholder: checked by its examples above.
    assert.ok(targets.includes(to.split("#")[0]), `${from} -> ${to}`);
    assert.equal(rules.find(([other]) => other === from)[2], 301);
  }
  for (const entry of sitePages.old_addresses) assert.ok(!paths.includes(entry.from), `${entry.from} would hide a page`);
});

test("LAUNCH_DATE gives the policy pages' effective date; unset, they say the day the site goes live", () => {
  assert.equal(launchDate({ LAUNCH_DATE: "2026-12-10" }), "December 10, 2026");
  assert.equal(effectiveText({ LAUNCH_DATE: " 2027-01-05 " }), "Effective January 5, 2027");
  assert.equal(launchDate({}), null);
  assert.equal(effectiveText({ LAUNCH_DATE: "" }), NOT_SET);
  for (const bad of ["2026-02-30", "12/10/2026", "2026-13-01", "soon"]) {
    assert.throws(() => launchDate({ LAUNCH_DATE: bad }), /LAUNCH_DATE is .*YYYY-MM-DD/, bad);
  }
});
