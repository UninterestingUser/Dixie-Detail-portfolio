// The hero photo, for the two pages that open with it: the homepage and the
// page behind the job sign, /drive-by/ (src/components/Hero.astro). It is
// the largest thing on a phone's first screen, so each page preloads it, in
// the sizes the page uses, a little lighter than the other photos. 750 fits
// a typical phone (412 points at 1.75x is 721 pixels), which would
// otherwise download the 828.
import { getImage } from "astro:assets";
import hero from "../assets/photos/hero.webp";

const HERO_WIDTHS = [480, 640, 750, 828, 1080, 1600, 2000];

export function heroPhoto() {
  return getImage({ src: hero, widths: HERO_WIDTHS, quality: 50, format: "webp" });
}
