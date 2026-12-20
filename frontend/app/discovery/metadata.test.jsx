// Check discovery through the same routes and first response that a crawler receives.
import { expect, test } from "bun:test";
import { renderToStaticMarkup } from "react-dom/server";
import { metadata } from "../layout";
import Home from "../page";
import robots from "../robots";
import sitemap from "../sitemap";
import { catalogue } from "../results";
import { reportJson } from "./index";

const HOME = "https://browserwars.ai/";

test("the canonical URL, feed, plain text and both social cards use public HTTPS URLs", () => {
  expect(metadata.metadataBase.href).toBe(HOME);
  expect(metadata.alternates.canonical).toBe(HOME);
  expect(metadata.openGraph.url).toBe(HOME);
  expect(metadata.openGraph.images).toEqual(metadata.twitter.images);
  expect(metadata.twitter.card).toBe("summary_large_image");
  expect(metadata.openGraph.images[0]).toMatchObject({ url: HOME + "preview.png", width: 1200, height: 630 });
  expect(metadata.robots).toMatchObject({ index: true, follow: true });
  const types = metadata.alternates.types;
  expect(types["text/plain"].map(link => link.url)).toEqual(["llms.txt", "llms-full.txt"]);
  expect(types["application/rss+xml"]).toBe("feed.xml");
});

test("search and named answer crawlers have the same public report and single canonical sitemap", () => {
  const { rules, sitemap: url } = robots();
  expect(url).toBe(HOME + "sitemap.xml");
  expect(sitemap()).toEqual([{ url: HOME }]);
  for (const name of ["*", "OAI-SearchBot", "ChatGPT-User", "Claude-SearchBot", "PerplexityBot", "Google-Extended"]) {
    expect(rules.some(rule => rule.userAgent === name)).toBe(true);
  }
  for (const rule of rules) {
    expect(rule.allow).toBe("/");
    expect(rule.disallow).toEqual(["/api/", "/fixtures/"]);
  }
});

test("the first response identifies the publisher and only the datasets that appear on the page", () => {
  const html = renderToStaticMarkup(<Home />);
  const source = html.match(/<script type="application\/ld\+json">([^<]+)<\/script>/)[1];
  const graph = JSON.parse(source)["@graph"];
  const node = type => graph.find(item => item["@type"] === type);
  expect(node("Organization").name).toBe("Oya Browser");
  expect(node("WebSite").url).toBe(HOME);
  expect(node("WebPage").mainEntity["@id"]).toBe(node("DataCatalog")["@id"]);
  const datasets = node("DataCatalog").dataset;
  const studies = catalogue().filter(study => study.status === "Measured");
  expect(datasets).toHaveLength(studies.length);
  for (const [idx, study] of studies.entries()) {
    const data = datasets[idx];
    expect(data.url).toBe(HOME + "#" + study.id);
    expect(data.name).toBe(study.title);
    expect(data.description).toContain(study.caveat);
    expect(data.variableMeasured).toEqual(study.metrics.map(metric => metric.label));
    expect(html).toContain(`<section id="${study.id}"`);
  }
});

test("unrun plans are omitted and markup in a future title cannot terminate a JSON-LD script", () => {
  const title = "</script><example>";
  const output = reportJson([{ status: "Interrupted" }, { ...catalogue()[0], title }]);
  expect(output).not.toContain("<");
  expect(JSON.parse(output)["@graph"].at(-1).dataset.map(item => item.name)).toEqual([title]);
});
