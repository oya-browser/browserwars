// Each host keeps its visual identity as the ranking changes between metrics.
import { ranked } from "../results/client";
import type { HostRow, Metric } from "../results/client";
import { ProviderMark } from "./ProviderMark";

const PERCENT = 100;

const BETTER = { lower: "Lower is better", higher: "Higher is better", none: "Unranked" } as const;

/** The card's header note: unit and which way is better, so a long bar is never read as a good one. */
const caption = (m: Metric) => `${m.unit} · ${BETTER[m.direction]}`;

/**
 * One bar per host from a zero baseline. A count out of a fixed total is drawn against that total, not
 * against the largest host. A measured zero keeps its empty track; fail, unmeasured and not offered
 * show their words, no track and no rank, so "nothing to compare" never looks like "zero" or "last".
 */
export function Chart({ metric, hosts }: { metric: Metric; hosts: HostRow[] }) {
  const max = metric.max ?? Math.max(0, ...hosts.map((h) => h.cells[metric.key]?.value ?? 0));
  return <figure className="chart">
    <div className="head"><h3>{metric.label}</h3><span>{caption(metric)}</span></div>
    <ol>{ranked(metric.key, metric.direction, hosts).map(({ host: h, rank }) => {
      const cell = h.cells[metric.key];
      const width = cell.value && max ? (cell.value / max) * PERCENT : 0;
      return <li key={h.slug} data-host={h.slug} title={h.note}>
        <span className="rank">{rank !== null && <><span className="sr">Rank </span>{rank}</>}</span>
        <ProviderMark slug={h.slug} />
        <span className="who">{h.name}</span>
        {cell.value == null ? <span className="track none" /> : <span className="track" aria-hidden="true">
          {width > 0 && <span className={cell.partial ? "bar partial" : "bar"} style={{ width: `${width}%` }} />}
        </span>}
        <span className={cell.value == null ? "val none" : "val"}>{cell.text}</span>
      </li>;
    })}</ol>
    <figcaption>{metric.define}</figcaption>
  </figure>;
}
