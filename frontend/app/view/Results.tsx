// Continuous report with independent sorting and comparison controls for each study.
"use client";
import type { ReactNode } from "react";
import type { Entry, Study } from "../results/client";
import { Chart } from "./Chart";
import { Compare } from "./Compare";
import { DataTable } from "./DataTable";
import { ProviderMark } from "./ProviderMark";
import { announce, useStudy } from "./useStudy";
import { Selector } from "./Selector";

const DATE = new Intl.DateTimeFormat("en-US", { dateStyle: "long", timeZone: "UTC" });
const SHORT_DATE = new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeZone: "UTC" });

/** A host's place on one comparable metric is independent of the reader's table order. */
function Measurements({ study }: { study: Study }) {
  const s = useStudy(study);
  const sortLabel = study.metrics.find((m) => m.key === s.sort?.key)?.label;
  return <>
    <div className="cards">{s.charted.map((m) => <Chart key={m.key} metric={m} hosts={study.hosts} />)}</div>
    <p className="provenance">{s.charted.some((m) => m.direction !== "none")
      ? "Ranks describe this run. Ties share a rank." : "These samples have no common basis for ranking."} The table starts in alphabetical order.</p>
    <Compare metrics={study.metrics} hosts={study.hosts} pair={s.pair} pick={s.pick} />
    <div className="table-heading">
      <h3>All numbers</h3>
      {s.sort && <button className="reset" onClick={s.resetSort}>Reset alphabetical order</button>}
      <p className="sr" aria-live="polite">{announce(s.sort, sortLabel)}</p>
    </div>
    <DataTable label={study.title} metrics={study.metrics} hosts={s.hosts} sort={s.sort} onSort={s.sortBy} />
  </>;
}

/** The same question can pass the grader without satisfying the study's zero-call requirement. */
function AutomationPilot({ task, trials }: NonNullable<Study["automation"]>) {
  return <article className="panel automation" aria-labelledby="automation-title">
    <div className="table-heading">
      <h3 id="automation-title"><ProviderMark slug="anchor" />Anchor Automation Tasks · Task {task}</h3>
      <span>Excluded from N+1</span>
    </div>
    <p>We tested two ways to save a workflow in new sessions. Neither used a first run from the ranked study.</p>
    {trials.map(({ source, route, day, first, generation, replay, usage }) =>
      <div className="automation-trial" key={source}>
        <div><h4>{route}</h4><time dateTime={day}>{SHORT_DATE.format(new Date(day))}</time></div>
        <dl>
          <div><dt>First run</dt><dd>{first}</dd></div>
          <div><dt>Workflow generation</dt><dd>{generation}</dd></div>
          <div><dt>Fresh session replay</dt><dd>{replay}</dd></div>
        </dl>
        {usage && <dl className="automation-usage">
          <div><dt>Planned AI steps</dt><dd>{usage.planned}</dd></div>
          <div><dt>Reported agent steps</dt><dd>{usage.steps}</dd></div>
          <div><dt>Navigation model calls</dt><dd>{usage.calls}</dd></div>
        </dl>}
      </div>)}
    <p>We disabled AI fallback. The grader checked the answer, but the agent step count alone cannot verify zero model calls.</p>
  </article>;
}

/** Keep the original protocol and any interrupted schedules distinct from ranked measurements. */
function SupportingEvidence({ study }: { study: Study }) {
  return <>
    {study.automation && <AutomationPilot {...study.automation} />}
    {study.checks && <div className="checks"><h3>Test method</h3>
      <ol>{study.checks.map((item) => <li key={item}>{item}</li>)}</ol>
    </div>}
    {study.interrupted?.map((report) => {
      const label = `${SHORT_DATE.format(new Date(report.day))} · Interrupted · ${report.attempts}/${report.scheduled} attempts`;
      return <article className="panel interruption" key={report.source}>
        <h3>{label}</h3>
        <p>{report.reason} Pass counts include all attempts. Medians use the {report.shared} rounds all six hosts passed. No ranks.</p>
        <DataTable label={label} metrics={study.metrics} hosts={report.hosts} sort={null} />
        <p>Anchor’s estimate includes $0.01 per session. Partial estimates exclude bandwidth.</p>
        <code>bench/hosts/runs/{report.source}</code>
      </article>;
    })}
  </>;
}

/** A first-run integration can have no corresponding replay sample. Count actual measured zeros. */
function coverage(study: Study) {
  const tested = study.hosts.filter((host) => !host.status).length;
  if (study.id !== "native") return `${tested} of ${study.hosts.length} hosts tested.`;
  const paired = study.hosts.filter((host) => host.cells.replayPassed?.value != null).length;
  return `${tested} hosts tested · ${paired} with paired replays`;
}

/** Keep dates and coverage visible at every destination, including a plan with no scores. */
function StudySection({ study }: { study: Entry }) {
  const heading = `title-${study.id}`;
  return <section id={study.id} aria-labelledby={heading} tabIndex={-1} className="study">
    <div className="study-heading">
      <h2 id={heading}>{study.title}</h2>
      <div className="dateline">{study.status === "Measured"
        ? <><time dateTime={study.day}>{DATE.format(new Date(study.day))}</time>
          <span>{coverage(study)}</span></> : study.status}</div>
    </div>
    <p>{study.intro}</p>
    {study.status === "Measured" ? <>
      <div role="note" className="notice"><span>{study.caveat} Built by Oya Browser, one of the hosts tested.</span></div>
      <Measurements study={study} />
      <SupportingEvidence study={study} />
    </> : <div className="panel protocol">
      <h3>How this test works</h3>
      <ol>{study.checks.map((item) => <li key={item}>{item}</li>)}</ol>
      <p>{study.status === "Interrupted" ? "Interrupted · Results incomplete." : "Not run. No results are available yet."}</p>
    </div>}
  </section>;
}

/** Include the server-rendered methodology in the index's scroll range. */
export function Results({ studies, children }: { studies: Entry[]; children: ReactNode }) {
  return <div id="results" className="wrap layout">
    <Selector studies={studies} />
    <div className="report">
      {studies.map((s) => <StudySection key={s.id} study={s} />)}
      {children}
    </div>
  </div>;
}
