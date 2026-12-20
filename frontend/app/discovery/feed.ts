// Publish one RSS item per measured section. A run date is not an editorial publication date.
import { catalogue, type Study } from "../results";
import { BRAND, DESCRIPTION, HOME, PUBLIC_CACHE, SECTION, studyLink } from "./constants";

function xml(text: string) {
  return text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
}

function item(study: Study) {
  const link = xml(studyLink(study.id));
  return `<item>
<title>${xml(study.title)}</title>
<link>${link}</link>
<guid isPermaLink="false">${link}/${xml(study.runs.join(","))}</guid>
<description>${xml(`${study.day} · ${study.intro} ${study.caveat}`)}</description>
</item>`;
}

/** Link readers to the exact section, omitting studies without publishable measurements. */
export function feedResponse() {
  const items = catalogue().filter(study => study.status === "Measured").map(item);
  const feed = `<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel>
<title>${BRAND}</title><link>${HOME}</link>
<atom:link href="${HOME}${SECTION.feed}" rel="self" type="application/rss+xml"/>
<description>${xml(DESCRIPTION)}</description>
${items.join("\n")}
</channel></rss>`;
  return new Response(feed, {
    headers: { "Content-Type": "application/rss+xml; charset=utf-8", "Cache-Control": PUBLIC_CACHE },
  });
}
