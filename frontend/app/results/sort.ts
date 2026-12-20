// Orders hosts the way the reader asked, keeping hosts with nothing to compare at the end.
import type { HostRow, Sort } from "./types";

/**
 * Sort by a metric; hosts without a number (fail, unmeasured, not offered) go last in their incoming
 * A–Z order, so asking for "lowest first" never puts a failure at the top as if it were a zero.
 * Array.prototype.sort is stable, so ties keep A–Z too.
 */
export function sortHosts(hosts: HostRow[], sort: Sort): HostRow[] {
  if (!sort) return hosts;
  const sign = sort.dir === "asc" ? 1 : -1;
  return [...hosts].sort((a, b) => {
    const x = a.cells[sort.key]?.value ?? null;
    const y = b.cells[sort.key]?.value ?? null;
    if (x == null || y == null) return (x == null ? 1 : 0) - (y == null ? 1 : 0);
    return (x - y) * sign;
  });
}

/** The next order when a column is clicked: lowest first, then highest first, then lowest again. */
export const nextSort = (current: Sort, key: string): Sort =>
  current?.key === key && current.dir === "asc" ? { key, dir: "desc" } : { key, dir: "asc" };

/** A host's place on one metric; `rank` is null where the host has no number, or the metric has no better direction. */
export type Placed = { host: HostRow; rank: number | null };

/**
 * Hosts best first on one metric. Ties share a rank and the next rank is skipped ("1, 2, 2, 4"), so a tie
 * is never broken by the alphabet. Hosts with nothing to compare follow, unranked, in their incoming order.
 */
export function ranked(key: string, direction: "lower" | "higher" | "none", hosts: HostRow[]): Placed[] {
  if (direction === "none") return hosts.map((host) => ({ host, rank: null }));
  const order = sortHosts(hosts, { key, dir: direction === "higher" ? "desc" : "asc" });
  const values = order.map((h) => h.cells[key]?.value ?? null);
  return order.map((host, i) => ({ host, rank: values[i] == null ? null : values.indexOf(values[i]) + 1 }));
}
