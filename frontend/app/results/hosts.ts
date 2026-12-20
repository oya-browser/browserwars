// Host names and deterministic ordering shared by the independent report formats.
import type { HostRow, Study } from "./types";

/** Display names. A host missing here fails the row test rather than showing a slug. */
export const NAMES: Record<string, string> = {
  anchor: "Anchor Browser", "browser-use": "Browser Use", browserbase: "Browserbase", kernel: "Kernel", oya: "Oya", steel: "Steel",
};

/**
 * Hosts in alphabetical order of their names, compared code point by code point so the order never
 * depends on the reader's locale. The default order must not read as a ranking.
 */
export const alphabetical = (slugs: string[]) =>
  [...slugs].sort((a, b) => ((NAMES[a] ?? a) < (NAMES[b] ?? b) ? -1 : 1));

/** Add missing participants for discovery without treating absence as a failed attempt. */
export function coverHosts(study: Study): Study {
  const bySlug = new Map(study.hosts.map((h) => [h.slug, h]));
  const slugs = alphabetical([...new Set([...Object.keys(NAMES), ...bySlug.keys()])]);
  const hosts = slugs.map((slug): HostRow => {
    const name = NAMES[slug];
    const absent = { value: null, text: "Not measured" };
    return bySlug.get(slug) ?? {
      slug, name, status: "Not measured", note: `${name} was outside this run.`,
      cells: Object.fromEntries(study.metrics.map((m) => [m.key, absent])),
    };
  });
  return { ...study, hosts };
}
