// Feed entries must open visible study sections and never invent an editorial date.
import { expect, test } from "bun:test";
import { GET } from "../feed.xml/route";
import { catalogue } from "../results";

test("the RSS feed is limited to measured studies on the canonical host", async () => {
  const response = GET();
  expect(response.headers.get("content-type")).toStartWith("application/rss+xml");
  const xml = await response.text();
  const measured = catalogue().filter(study => study.status === "Measured");
  expect(xml.match(/<item>/g)).toHaveLength(measured.length);
  expect(xml).not.toMatch(/<pubDate>|<lastBuildDate>|&(?!amp;|lt;|gt;)/);
  for (const study of measured) {
    expect(xml).toContain(`<link>https://browserwars.ai/#${study.id}</link>`);
    expect(xml).toContain(`<title>${study.title}</title>`);
  }
});
