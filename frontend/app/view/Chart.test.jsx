// Provider identity must survive changes in rank, missing metrics and asset availability.
import { expect, test } from "bun:test";
import { existsSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { catalogue } from "../results";
import { Chart } from "./Chart";

test("each host has the same local decorative mark beside its name on every chart", () => {
  const files = { anchor: "anchor.png", "browser-use": "browser-use.png", browserbase: "browserbase.svg",
    kernel: "kernel.png", oya: "oya.svg", steel: "steel.svg" };
  for (const file of Object.values(files)) expect(existsSync(new URL(`../../public/providers/${file}`, import.meta.url))).toBe(true);
  for (const study of catalogue().filter((s) => s.status === "Measured")) {
    for (const metric of study.metrics.filter((m) => m.chart)) {
      const chart = renderToStaticMarkup(<Chart hosts={study.hosts} metric={metric} />);
      for (const host of study.hosts) {
        const row = chart.split(`data-host="${host.slug}"`)[1].split("</li>")[0];
        const icon = row.match(/<img [^>]*>/)?.[0];
        for (const attr of [`src="/providers/${files[host.slug]}"`, 'width="18"', 'height="18"', 'alt=""']) expect(icon).toContain(attr);
        expect(row).toContain(`<span class="who">${host.name}</span>`);
      }
    }
  }
});

test("a new host without an asset still has a name and a measured zero keeps its rank", () => {
  const hosts = [{ slug: "example", name: "Example", cells: { count: { value: 0, text: "0/1" } } }];
  const metric = { key: "count", label: "Count", direction: "higher", unit: "runs", max: 1 };
  const chart = renderToStaticMarkup(<Chart hosts={hosts} metric={metric} />);
  expect(chart).not.toContain("<img");
  expect(chart).toContain('class="who">Example</span>');
  expect(chart).toContain('Rank </span>1</span>');
  expect(chart).toContain('class="track"');
  expect(chart).not.toContain('class="bar"');
});
