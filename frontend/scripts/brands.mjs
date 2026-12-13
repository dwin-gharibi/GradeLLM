// Artwork from Simple Icons (CC0). Brand names and marks belong to their owners.
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import * as icons from "simple-icons";
const lookup = new Map(Object.values(icons).map((icon) => [icon.slug, icon]));
const brands = JSON.parse(
  readFileSync(new URL("../src/lib/brands.json", import.meta.url), "utf8"),
);
const target = new URL("../public/brand-icons/", import.meta.url);
mkdirSync(target, { recursive: true });
const flowMarks = new Set([
  "github",
  "gitlab",
  "moodle",
  "googleclassroom",
  "canvas",
  "figma",
  "telegram",
  "discord",
  "googlesheets",
  "ntfy",
]);
for (const name of new Set(Object.values(brands))) {
  const icon = lookup.get(name);
  if (!icon || (icon.license && icon.license.type !== "CC0-1.0"))
    throw Error("Review brand asset for " + name);
  if (flowMarks.has(name)) {
    writeFileSync(
      new URL(name + "-mono.svg", target),
      `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path fill="black" d="${icon.path}"/></svg>\n`,
    );
  }
  const [r, g, b] = icon.hex.match(/../g).map((v) => parseInt(v, 16));
  const dark = r * 0.2126 + g * 0.7152 + b * 0.0722 > 175;
  const tile = dark ? "#20202b" : "#fff";
  writeFileSync(
    new URL(name + ".svg", target),
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40"><rect width="40" height="40" rx="10" fill="${tile}"/><path transform="translate(8 8)" fill="#${icon.hex}" d="${icon.path}"/></svg>\n`,
  );
}
