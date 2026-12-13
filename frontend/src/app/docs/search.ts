import { guides, guideUrl } from "./guides";
import index from "./sections.json";

const headings: Record<string, Record<string, string>> = index;
function normalize(value: string) {
  return value
    .toLowerCase()
    .replace(/[-_./]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

const entries = guides.flatMap((guide) => {
  const base = guideUrl(guide);
  return [
    {
      guide,
      href: base,
      title: guide.nav,
      detail: guide.summary,
      text: normalize(Object.values(guide).join(" ")),
      section: false,
    },
    ...Object.entries(headings[guide.slug] ?? {}).map(([id, title]) => ({
      guide,
      href: base + "#" + id,
      title,
      detail: guide.nav,
      text: normalize(title + " " + id),
      section: true,
    })),
  ];
});

export function searchGuides(query: string) {
  const phrase = normalize(query);
  if (!phrase) return [];
  const terms = phrase.split(" ");
  return entries
    .flatMap((item) => {
      if (!terms.every((term) => item.text.includes(term))) return [];
      const title = normalize(item.title);
      const score =
        title === phrase
          ? 0
          : item.section
            ? terms.length > 1 && title.includes(phrase)
              ? 1
              : 4
            : title.includes(phrase)
              ? 2
              : 3;
      return [{ ...item, score }];
    })
    .sort((a, b) => a.score - b.score);
}
