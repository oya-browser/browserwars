// Two hosts side by side on every metric of a study: values only, no difference and no winner.
import type { HostRow, Metric } from "../results/client";
import { ProviderMark } from "./ProviderMark";

type Props = { metrics: Metric[]; hosts: HostRow[]; pair: [string, string]; pick: (slot: 0 | 1, slug: string) => void };

/** A host picker; the second one cannot pick the host the first one already holds. */
function HostSelect({ label, value, hosts, taken, onPick }:
  { label: string; value: string; hosts: HostRow[]; taken?: string; onPick: (slug: string) => void }) {
  return <label>{label}<select value={value} onChange={(e) => onPick(e.target.value)}>
    <option value="">Choose a host</option>
    {hosts.map((h) => <option key={h.slug} value={h.slug} disabled={h.slug === taken}>{h.name}</option>)}
  </select></label>;
}

/** The compare panel; until two hosts are chosen it says what to do instead of showing an empty grid. */
export function Compare({ metrics, hosts, pair, pick }: Props) {
  const [a, b] = pair.map((slug) => hosts.find((h) => h.slug === slug));
  const byName = [...hosts].sort((x, y) => (x.name < y.name ? -1 : 1));
  return <div className="compare panel">
    <h3>Compare two hosts</h3>
    <div className="pickers">
      <HostSelect label="Host" value={pair[0]} hosts={byName} onPick={(s) => pick(0, s)} />
      <HostSelect label="With" value={pair[1]} hosts={byName} taken={pair[0]} onPick={(s) => pick(1, s)} />
    </div>
    {[a, b].map((h) => h?.note && <p key={h.slug}>{h.name} · {h.status}. {h.note}</p>)}
    {a && b
      ? <dl><div className="names"><dt className="sr">Host</dt>
          {[a, b].map((h) => <dd key={h.slug}><ProviderMark slug={h.slug} />{h.name}</dd>)}
        </div>{metrics.map((m) => <div key={m.key}>
          <dt>{m.label}</dt><dd>{a.cells[m.key].text}</dd><dd>{b.cells[m.key].text}</dd>
        </div>)}</dl>
      : <p>Pick two hosts to see their numbers side by side.</p>}
  </div>;
}
