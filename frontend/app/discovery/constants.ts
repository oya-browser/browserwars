// All representations, including requests to www, identify the same public report.

/** Never build public links from the request host or a temporary preview domain. */
export const HOME = "https://browserwars.ai/";
export const BRAND = "BrowserWars";
export const TITLE = "BrowserWars | Agent browser and infrastructure benchmarks";
export const DESCRIPTION = "Compare six browser hosts across WebArena tasks, workflow replay and Playwright benchmarks. Explore results, methods and limitations. Coverage varies by study.";
export const PUBLISHER = { name: "Oya Browser", url: "https://oyabrowser.com/" };
export const PUBLIC_CACHE = "public, max-age=300, s-maxage=3600";
export const CARD = {
  url: `${HOME}preview.png`, width: 1200, height: 630, type: "image/png",
  alt: "BrowserWars agent browser and infrastructure benchmarks, built by Oya Browser",
};
export const SECTION = {
  index: "llms.txt", report: "llms-full.txt", feed: "feed.xml", method: "#method",
} as const;

/** Each report heading is a fragment of the same canonical page. */
export function studyLink(id: string) {
  return `${HOME}#${id}`;
}
