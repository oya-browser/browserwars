// One study's reader choices: the order, and the two hosts being compared.
"use client";
import { useState } from "react";
import { nextSort, sortHosts } from "../results/client";
import type { Sort, Study } from "../results/client";

/** The table's order and the compare panel's pair. Cards rank themselves, each on its own metric. */
export function useStudy(study: Study) {
  const [sort, setSort] = useState<Sort>(null);
  const [pair, setPair] = useState<[string, string]>(["", ""]);
  return {
    charted: study.metrics.filter((m) => m.chart), sort, pair, hosts: sortHosts(study.hosts, sort),
    sortBy: (key: string) => setSort((current) => nextSort(current, key)),
    resetSort: () => setSort(null),
    pick: (slot: 0 | 1, slug: string) => setPair((p) => (slot === 0 ? [slug, p[1] === slug ? "" : p[1]] : [p[0], slug])),
  };
}

/** What the live region says after the order changes. */
export const announce = (sort: Sort, sortLabel?: string) =>
  sort ? `Sorted by ${sortLabel}, ${sort.dir === "asc" ? "lowest" : "highest"} first.` : "Hosts in alphabetical order.";
