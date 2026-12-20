// The benchmark's published results, rendered on the server from copied evidence: no Worker, model or network needed.
import { Theme } from "./Theme";
import { GitHubMark, Icon } from "./Icons";
import { reportJson } from "./discovery";
import { ANCHOR_PASSED, RUNNER, TASKS, TIMEOUT_S, agentModelEvidence, catalogue, type Entry } from "./results";
import { Results } from "./view";

const REPOSITORY = "https://github.com/oya-browser/browserwars";
const SOURCE_LABEL = "View source on GitHub";

/** Keep the author and report anchors available before hydration. */
function Header() {
  return <header id="top"><div className="wrap nav">
    <a className="brand" href="#top"><img src="/icon.svg" alt="" width="28" height="28" />BrowserWars</a>
    <nav aria-label="Report">
      <a href="#native">Agent browsers</a><a href="#script">Infrastructure</a><a href="#method">Methodology</a>
    </nav>
    <a className="credit" href="https://oyabrowser.com">Built by Oya Browser <Icon name="arrow" /></a>
    <div className="nav-tools">
      <a href={REPOSITORY} aria-label={SOURCE_LABEL} title={SOURCE_LABEL}><GitHubMark /></a>
      <Theme />
    </div>
  </div></header>;
}

/** Keep each definition beside its source so readers can search and print the complete report. */
function Measured({ entries }: { entries: Entry[] }) {
  return <div className="definitions"><h3>How each number is measured</h3>
    {entries.filter((s) => s.status === "Measured").map((s) => <div key={s.id} className="evidence">
      <h4>{s.label}</h4>
      <p>Evidence:{s.runs.map((run) => <span key={run}> <code>bench/hosts/runs/{run}</code></span>)}</p>
      {s.automation?.trials.map(({ route, day, source }) =>
        <p key={source}>Anchor Automation Tasks · {route} · {day} <code>bench/hosts/runs/{source}</code></p>)}
      <dl className="defs">{s.metrics.map((m) => <div key={m.key}><dt>{m.label}</dt><dd>{m.define}</dd></div>)}</dl>
    </div>)}
  </div>;
}

/** Keep the split-run disclosure and limits available from every study. */
function Method({ entries }: { entries: Entry[] }) {
  const model = agentModelEvidence();
  return <section id="method" aria-labelledby="title-method" tabIndex={-1}>
    <h2 id="title-method">Methodology</h2>
    <div><h3>How the studies differ</h3>
      <p>Own agents and replay measures how often a vendor’s agent succeeds on the first run and how often its saved workflow repeats that success without a model navigating the browser.</p>
      <p>Shared agent uses one agent across hosts.</p>
      {model && <p>Both agent studies requested <code>{model.requested}</code>.{" "}
        <a href="https://aistudio.google.com/docs/changelog#10-08-2026">Google automatically routes these requests</a> to <code>{model.reported}</code>.
        In these studies, the Gemini API reported that version for all {model.passed} passing attempts.
        In Own agents and replay, the version applies only to the shared step that reads the final answer.</p>}
      <p>Same script measures handover, first page, script execution, command latency and estimated cost without a model.</p>
    </div>
    <div><h3>Where and when the studies ran</h3>
      <p>Every study on this page ran on December 20, 2026 from one runner: a Google Cloud <code>e2-standard-4</code> VM
        running Ubuntu 24.04 in <code>us-central1</code>, recorded in the Same script evidence as <code>{RUNNER}</code>. Results from
        earlier days and from other runners were removed, so every row in a study shares the same day, runner and schedule.</p>
      <p>Oya’s cloud runs in the same Google Cloud region as this runner. The other hosts’ regions are not verified,
        so the timings may favor hosts closer to it. <code>bench/hosts/SETUP.md</code> describes how to start the same runner.</p>
    </div>
    <div><h3>How Own agents and replay was run</h3>
      <p>The December 20 study completed all {TASKS} WebArena Verified 1.2.3 shopping_admin tasks in one run, with all six hosts
        in the same schedule. Each attempt got a fresh signed-in session, {TIMEOUT_S} seconds and the official grader.
        Browser Use was also told to use its extract action. First-run scores use all {TASKS} tasks.</p>
      <p>For N+1, the denominator is that host’s first-run passes. Each pass gets one chance to repeat the same task
        in a fresh signed-in session. Only a saved workflow that passes the grader with zero navigation model calls counts.
        Failed first runs never count as replay misses. Hosts without paired replays receive no rank.</p>
      <p>For Oya we count requests to model endpoints and check for fallback. For Browser Use we replace the model
        with a counter that stops replay on any call. For Browserbase we infer zero calls only when Stagehand reports
        a cache hit with zero input and output tokens.</p>
      <p>After browser navigation ends, Gemini reads the final page for the grader. Its call is excluded from the
        navigation count and included in the time. These results do not establish that the entire process ran without a model.</p>
      <p>Anchor Browser ran the same tasks in the same run with <a href="https://docs.anchorbrowser.io/agentic-browser-control/ai-task-completion">Perform Web Task</a>.
        None of Anchor’s {ANCHOR_PASSED} passing runs saved a workflow for replay.</p>
      <p>For task 344 we separately tested conversion of a finished session and an <a href="https://docs.anchorbrowser.io/advanced/demonstrations-api">agent-recorded demonstration</a>.
        Generation time includes submission and workflow checks. First run and replay times include the shared answer reader.
        We replayed the saved version once with <a href="https://docs.anchorbrowser.io/advanced/self-healing#turning-ai-fallback-off">AI fallback off</a> in a fresh signed-in browser.
        The <a href="https://docs.anchorbrowser.io/api-reference/browser-sessions/get-browser-session">session</a> reported zero agent steps.
        The <a href="https://docs.anchorbrowser.io/api-reference/tasks/get-task-run-status">run status</a> did not report navigation model calls.</p>
    </div>
    <Measured entries={entries} />
    <div><h3>What this cannot show</h3>
      <p>Built by Oya Browser, one of the hosts tested.</p>
      <p>Provider regions are not verified, so timings mix each host&apos;s speed with its distance from the runner and the test site.
        Ranks describe this run. Ties share a rank. Own agents and replay used one round per task,
        so a few tasks either way may be chance.
        Controlled compatibility, Session persistence, File transfer and Idle resume observed each host once, with no retries.
        Account tiers are undisclosed in Concurrency, and browser builds and starting states differ or are missing in Shared agent and Same script.
        In Own agents and replay, median times and tokens cover only the runs that passed, which are different tasks for each host, so they are not
        like-for-like and are not charted. Costs are estimates at public list rates, not invoices.
        &quot;Not measured&quot; means a host was outside that run or we could not verify a metric. &quot;Not offered&quot; reflects vendor docs read on 2026-12-13 and may change.</p>
      <p>The full method is in <code>bench/hosts/METHOD.md</code>.</p>
    </div>
  </section>;
}

/** Results first, ranked per metric, with their limits stated once in the methodology; the page states ranks and leaves the conclusion to the reader. */
export default function Home() {
  const entries = catalogue();
  const measured = entries.filter((s) => s.status === "Measured").length;
  const interrupted = entries.filter((s) => s.status === "Interrupted").length;
  const remaining = entries.length - measured - interrupted;
  return <>
    <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: reportJson(entries) }} />
    <Header />
    <main>
      <div className="masthead"><div className="wrap lead">
        <div className="summary">{measured} studies measured{remaining > 0 && ` · ${remaining} not run`}{interrupted > 0 && ` · ${interrupted} interrupted`}</div>
        <h1>Browser benchmarks</h1>
        <p>Explore agent browsers and infrastructure across six hosts. Coverage varies by study.</p>
      </div></div>
      <Results studies={entries}><Method entries={entries} /></Results>
    </main>
    <footer className="wrap">
      <span>BrowserWars.ai</span>
      <a href={REPOSITORY}>{SOURCE_LABEL}</a>
      <a href="#top">Back to top ↑</a>
    </footer>
  </>;
}
