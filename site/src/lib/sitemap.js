// sitemap.xml, written at build time (astro.config.mjs): every public page
// on https://dixiedetail.com, the pages and the city pages of
// data/site-pages.yaml, at their canonical addresses (decision 0160).

import { CANONICAL_ORIGIN } from "../../shared/hosts.js";

// Every public page's path, in the order of data/site-pages.yaml.
export function publicPaths(sitePages) {
  return [...Object.values(sitePages.pages).map((page) => page.path), ...sitePages.cities.map((city) => `/${city.slug}/`)];
}

export function sitemapXml(paths) {
  const urls = paths.map((path) => `  <url><loc>${CANONICAL_ORIGIN}${path}</loc></url>`);
  return `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls.join("\n")}\n</urlset>\n`;
}
