// The shapes the server hands the interactive results view: display values only, no raw evidence.

/** One value: a number to draw and sort by, or null when there is nothing to compare (fail, unmeasured, not offered). */
export type Cell = { value: number | null; text: string; partial?: boolean };

/**
 * A measure. `direction` orders comparable observations. Use "none" for text and unmatched samples.
 * `max` is the full scale of a count out of a fixed total, so 12 of 20 never draws as a full bar.
 */
export type Metric = {
  key: string; label: string; unit: string; direction: "lower" | "higher" | "none"; chart: boolean; define: string; max?: number;
};

/** A host's values in one study; `note` explains a host that has no values at all. */
export type HostRow = { slug: string; name: string; status?: "Not measured" | "Not offered"; note?: string; cells: Record<string, Cell> };

/** One independent pilot has no sortable values or rank. A missing replay has no usage evidence. */
export type AutomationTrial = {
  source: string; day: string; route: string; first: string; generation: string; replay: string;
  usage: { planned: string; steps: string; calls: string } | null;
};

/** A study as the page shows it. `runs` are its evidence folders: more than one when a run was split. */
export type Study = {
  group: "Agent browsers" | "Browser infrastructure"; status: "Measured"; checks?: string[]; day: string; caveat: string;
  automation?: { task: number; trials: AutomationTrial[] };
  interrupted?: { source: string; day: string; hosts: HostRow[]; shared: number; attempts: number; scheduled: number; reason: string }[];
  id: string; label: string; title: string; intro: string; runs: string[]; metrics: Metric[]; hosts: HostRow[];
};

/** The reader's chosen order: a metric and a direction, or null for A–Z. */
export type Sort = { key: string; dir: "asc" | "desc" } | null;

/** Plans have no result fields, so they cannot silently become a zero in a chart. */
export type Plan = {
  id: string; label: string; title: string; intro: string; checks: string[]; status: "Not run" | "Interrupted";
  group: "Browser infrastructure";
};

/** The selector includes each method even before a live run exists. */
export type Entry = Study | Plan;
