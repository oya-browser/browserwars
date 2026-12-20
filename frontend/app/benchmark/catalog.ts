// One protocol catalog drives the run sheets, grading rules and on-screen methodology.
import { tasks } from "./tasks";

const portals = Object.keys(tasks);
const publicTasks = ["WebArena Verified", "Online-Mind2Web", "BU Bench", "WorkArena", "WebVoyager"];
const compatibility = ["Dynamic rendering", "Nested frames", "Shadow DOM", "Data tables", "Virtual scrolling",
  "Date picker", "Upload", "Download integrity", "Tabs", "Popups", "PDF", "Drag and drop", "WebSocket", "Infinite scroll"];
const hosts = ["Browserbase", "Kernel", "Steel", "Anchor Browser"];
/** Agent and tool studies keep the host constant, with a shared driver harness for tool studies. */
export const agents = ["Browser Use", "Stagehand", "Skyvern"];
/** Tool comparisons change the named interface exposed to a common agent loop. */
export const tools = ["agent-browser", "Playwright MCP", "Chrome DevTools MCP", "BrowserSkill MCP"];
const all = [...agents, ...hosts, ...tools];

/** Compare the same engine and build within each cohort. Support depends on the provider. */
export const engines = ["Chromium", "Firefox", "WebKit"];
/** Each metric uses a fixed aggregation. Rates use every attempt, including failed trials. */
export type Metric = { label: string; unit: string; rule: "rate" | "event" | "median" | "tokens" | "cost" | "efficiency"; higher: boolean };
const rate = (label: string): Metric => ({label, unit: "%", rule: "rate", higher: true});
const event = (label:string): Metric => ({label, unit:"%", rule:"event", higher:false});
const median = (label: string, unit = "ms", higher = false): Metric => ({label, unit, rule: "median", higher});
const cost: Metric = {label:"Cost per success", unit:"USD", rule:"cost", higher:false};
const tokens: Metric = {label:"Tokens per success", unit:"tokens", rule:"tokens", higher:false};

/** One board captures one family of questions. Pick a metric and case before collecting data. */
export type Board = {
  name: string; cases: string[]; metrics: Metric[]; peers: string[]; model: boolean; instructions: string;
};

/** Only controlled fixtures are eligible for access, authentication and fault injection. */
export const boards: Board[] = [
  { name:"Agent intelligence", cases:[...publicTasks, ...portals], metrics:[rate("Task completion")],
    model:true, peers:all, instructions:"Pin a task ID and release. Apply the same official evaluator or verify the mock submission in server state." },
  { name:"Token efficiency", cases:[...portals, ...publicTasks], model:true, peers:all,
    metrics:[tokens, {label:"Successes per million tokens", unit:"per 1M", rule:"efficiency", higher:true},
      median("Input tokens","tokens"), median("Output tokens","tokens"), median("Model calls","calls"),
      median("Tool definitions","tokens"), median("First observation","tokens"), median("Later observations","tokens"),
      median("Context growth","tokens/step"), median("Tool calls","calls"), median("Context reduction","%",true)],
    instructions:"Use fresh runs. Count all model usage, including failed attempts. Exclude grading. Freeze prompts, tools and model settings." },
  { name:"Speed", cases:[...portals, ...compatibility], metrics:[median("Completion time")], model:true, peers:all,
    instructions:"Time from task dispatch to verified completion. Use only pairs where both succeeded and show failures separately." },
  { name:"Website accessibility", cases:["Authorized landing page", "Session continuity", "Regional availability"],
    metrics:[rate("Verified access"), event("Challenge rate"), event("CAPTCHA rate"), event("Denial rate"), event("False positive rate"), median("Verification latency")],
    model:false, peers:hosts, instructions:"Use an authorized test page and a fixed expected marker. Record challenge, denial or error separately. A response alone does not prove access." },
  { name:"Authentication", cases:["Test CAPTCHA recognition","Human handoff","Session preservation","Resume after approval",
      "Failed verification","Expired verification","Test email OTP","Test SMS OTP","Test TOTP","Session expiration"],
    metrics:[rate("Correct handling"), median("Verification latency")], model:true, peers:all,
    instructions:"Use synthetic identities and test challenges. Verify the required pause, handoff, refusal or resume against fixture state. Fix human response delay." },
  { name:"Infrastructure", cases:["Cold startup","Warm startup","Session creation","CDP connection","Navigation","Screenshot",
      "Accessibility tree","DOM extraction","Click","Form fill","Upload","Queue","Provisioning","Command throughput",
      "Concurrent sessions","Isolation","Cleanup","Recovery","Reconnect","Budget enforcement","Tenant isolation","Webhook","Durability"],
    metrics:[median("Latency"),median("P95 latency"),median("P99 latency"),rate("Check passed"),median("Throughput","operations/s",true),median("Transfer rate","MB/s",true)],
    model:false, peers:hosts, instructions:"Run the same scripted operation at one fixed concurrency and resource limit. Reset the fixture and match cache state between attempts." },
  { name:"Memory & CPU", cases:["Idle session","Active workflow",...compatibility], model:false, peers:hosts,
    metrics:[median("Peak session RSS","MiB"), median("CPU utilization","%"), median("Network traffic","bytes")],
    instructions:"Use the same process boundary, hardware allocation, sampling interval and observation window. Withhold results when telemetry is unavailable." },
  { name:"Replay", cases:["Exact replay","Changed data","Model-free replay","Self-healing replay","Repeated workflow"],
    metrics:[cost,rate("Replay completion"),median("Completion time"),tokens], model:true, peers:all,
    instructions:"Use equivalent recordings from the same task. Keep replay mode, input changes and repeat count fixed. Report recording costs separately." },
  { name:"Enterprise", cases:portals, metrics:[rate("Verified completion"),cost,tokens], model:true, peers:all,
    instructions:"Use fictional patient records and identical attachments. Require one correct submission with the matching status and reference." },
  { name:"Reliability", cases:["Changed label","Changed element ID","Slow response","Unexpected dialog","Expired session",
      "Network interruption","Validation error","Duplicate warning","Changed workflow","Browser restart", ...compatibility],
    metrics:[rate("Successful recovery"),median("Recovery time"),median("Extra tokens","tokens"),median("Duplicate actions","actions")],
    model:true, peers:all, instructions:"Replay the same scripted fault or compatibility case at the same step. Verify final state and fail any duplicate submission." },
  { name:"Economics", cases:[...portals,...publicTasks], metrics:[cost], model:true, peers:all,
    instructions:"Use one dated price schedule. Include model, browser, network and intervention costs for every attempt. Exclude the grader." },
];

/** Keep unsupported combinations out of the picker and the validator alike. */
export function metricsFor(board: Board, fixture: string) {
  if (board.name !== "Infrastructure") return board.metrics;
  const label = new Map([
    ["Upload","Transfer rate"], ["Provisioning","Throughput"], ["Command throughput","Throughput"],
    ...["Isolation","Cleanup","Reconnect","Budget enforcement","Tenant isolation","Durability","Concurrent sessions"]
      .map(key => [key, "Check passed"] as const),
  ]).get(fixture) ?? "Latency";
  return board.metrics.filter(metric => label === "Latency" ? metric.unit === "ms" : metric.label === label);
}
