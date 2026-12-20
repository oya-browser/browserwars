// Continuous report with independent sorting and comparison controls for each study.
"use client";
import type { ReactNode } from "react";
import type { Entry, Study } from "../results/client";
import { Chart } from "./Chart";
import { Compare } from "./Compare";
import { DataTable } from "./DataTable";
import { announce, useStudy } from "./useStudy";
import { Selector } from "./Selector";

const DATE = new Intl.DateTimeFormat("en-US", { dateStyle: "long", timeZone: "UTC" });

/** A host's place on one comparable metric is independent of the reader's table order. */
function Measurements({ study }: { study: Study }) {
  const s = useStudy(study);
  const sortLabel = study.metrics.find((m) => m.key === s.sort?.key)?.label;
  return <>
    <div className="cards">{s.charted.map((m) => <Chart key={m.key} metric={m} hosts={study.hosts} />)}</div>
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
/** Keep the test method beside the measurements it produced. */
function SupportingEvidence({ study }: { study: Study }) {
  return <>
    {study.checks && <div className="checks"><h3>Test method</h3>
      <ol>{study.checks.map((item) => <li key={item}>{item}</li>)}</ol>
    </div>}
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
