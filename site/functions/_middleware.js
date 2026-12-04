// Cloudflare Pages middleware, run before every request (shared/hosts.js):
// www.dixiedetail.com redirects permanently to dixiedetail.com, and every
// address but dixiedetail.com, such as dixie-detail.pages.dev and the
// preview builds, keeps noindex on every response and a robots.txt that
// disallows everything. dixiedetail.com is served as built, with the
// _headers and _redirects files applied as usual.

import { NOINDEX, route } from "../shared/hosts.js";

export async function onRequest(context) {
  const action = route(context.request.url);
  if (action.redirect) return Response.redirect(action.redirect, 301);
  if (action.robots) {
    return new Response(action.robots, { headers: { "Content-Type": "text/plain; charset=utf-8", "X-Robots-Tag": NOINDEX } });
  }
  const response = await context.next();
  if (!action.noindex) return response;
  const marked = new Response(response.body, response);
  marked.headers.set("X-Robots-Tag", NOINDEX);
  return marked;
}
