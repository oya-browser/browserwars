// Every number in a study, sortable by the reader; a host without values shows its reason across the row.
import type { HostRow, Metric, Sort } from "../results/client";
import { ProviderMark } from "./ProviderMark";

const ARIA_SORT = { asc: "ascending", desc: "descending" } as const;

/** A header is a sort button only when its column has numbers to order. */
function Head({ m, sort, onSort }: { m: Metric; sort: Sort; onSort: (key: string) => void }) {
  const active = sort?.key === m.key;
  if (m.direction === "none" && !m.chart) return <th scope="col">{m.label}</th>;
  return <th scope="col" aria-sort={active ? ARIA_SORT[sort.dir] : undefined}>
    <button className="sort" onClick={() => onSort(m.key)}>{m.label}<span aria-hidden="true">{active ? (sort.dir === "asc" ? " ↑" : " ↓") : " ↕"}</span></button>
  </th>;
}

/** Keep the host beside each row while the reader scrolls through the study's metrics. */
export function DataTable({ label, metrics, hosts, sort, onSort }:
  { label: string; metrics: Metric[]; hosts: HostRow[]; sort: Sort; onSort?: (key: string) => void }) {
  return <div className="panel scroll" role="region" aria-label={label} tabIndex={0}>
    <table>
      <caption className="sr">{label}</caption>
      <thead><tr><th scope="col">Host</th>{metrics.map((m) => onSort ? <Head key={m.key} m={m} sort={sort} onSort={onSort} /> : <th scope="col" key={m.key}>{m.label}</th>)}</tr></thead>
      <tbody>{hosts.map((h) => <tr key={h.slug}>
        <th scope="row"><ProviderMark slug={h.slug} />{h.name}</th>
        {h.status
          ? <td colSpan={metrics.length}>{h.status}. {h.note}</td>
          : metrics.map((m) => <td key={m.key}>{h.cells[m.key].text}</td>)}
      </tr>)}</tbody>
    </table>
  </div>;
}
