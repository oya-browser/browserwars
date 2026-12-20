// Synthetic observations exercise protocol invariants without models, browsers or cloud accounts.
import { expect, test } from "bun:test";
import { boards, evaluate, initial, metricsFor, plan, readSheet, requiresValue, tail } from "./index";

function specimen(change = {}) {
  const selection = {...initial,build:"123.0", ...change};
  const sheet = plan(selection, 10);
  sheet.date = "2026-10-01";
  sheet.versions = {oya:"1.0", peer:"2.0"};
  Object.assign(sheet.settings, {fixedVersion:"1",taskId:"test",region:"us-east",startingState:"fresh"});
  for (const k in sheet.settings) if (k.endsWith("Hash")) sheet.settings[k] = "a".repeat(64);
  const model = sheet.settings.model !== "none";
  let id = 0;
  for (const pair of sheet.pairs) for (const side of ["oya","peer"]) {
    Object.assign(pair[side], {observed:{...sheet.settings},version:sheet.versions[side],
      trace:String(++id).padStart(64,"0"),outcome:"pass",wallMs:100,calls:model?1:0,input:model?10:0,
      output:model?5:0,costMicros:2000,value:requiresValue(selection)?15:null,
      samples:tail(selection)?Array.from({length:100},(_,i)=>i+1):[]});
  }
  return sheet;
}

for (const board of boards) test(board.name + " round-trips eligible combinations", () => {
  for (const fixture of board.cases) for (const metric of metricsFor(board,fixture)) {
    for (const peer of board.peers) {
    const sheet = specimen({board:board.name,fixture,metric:metric.label,peer});
    const result = evaluate(readSheet(JSON.stringify(sheet)),sheet.selection).result;
    expect(result.leader).toBe("tie");
    expect(result.delta).toBe(0);
    }
  }
});

test("pilot rates retain failures and report signed percentage points", () => {
  const sheet = specimen();
  sheet.pairs[0].oya.outcome = "fail";
  expect(evaluate(sheet).result).toMatchObject({leader:"peer",delta:-20,oya:{failures:1}});
});
test("a mismatched or partial schedule never gets a rank", () => {
  const sheet = specimen();
  sheet.pairs[0].oya.outcome = null;
  sheet.pairs[0].oya.trace = "";
  expect(evaluate(sheet)).toEqual({completed:4,result:null});
  sheet.pairs[0].first = "oya";
  expect(()=>evaluate(sheet)).toThrow("order");
});
test("the selected cohort must match", () => {
  const sheet=specimen();
  expect(()=>evaluate(sheet,{...sheet.selection,peer:"Kernel"})).toThrow("same board");
});
test("every observed control is pinned independently", () => {
  for (const key of Object.keys(specimen().settings)) {
    const sheet = specimen();
    sheet.pairs[2].peer.observed[key] = "mismatch";
    expect(()=>evaluate(sheet)).toThrow("controls");
  }
});
test("agent comparisons cannot substitute a host", () => {
  const sheet=specimen();
  sheet.settings.fixed = "Another host";
  expect(()=>evaluate(sheet)).toThrow("Counterpart");
});
test("script-only comparisons reject inferred model usage", () => {
  const sheet=specimen({board:"Infrastructure",fixture:"Cold startup",metric:"Latency",peer:"Kernel"});
  sheet.pairs[1].peer.input = 20;
  expect(()=>evaluate(sheet)).toThrow("usage");
});
test("cost includes failures and never divides by zero", () => {
  const sheet = specimen({board:"Economics",metric:"Cost per success"});
  sheet.pairs[0].oya.outcome = "fail";
  expect(evaluate(sheet).result.oya.score).toBe(0.0025);
  for (const pair of sheet.pairs) pair.peer.outcome = "fail";
  expect(evaluate(sheet).result.leader).toBeNull();
});
test("tokens per success retain failed attempts", () => {
  const sheet = specimen({board:"Token efficiency",metric:"Tokens per success"});
  sheet.pairs[0].peer.outcome = "fail";
  expect(evaluate(sheet).result).toMatchObject({delta:-3.75,leader:"oya"});
});
test("speed drops unmatched successes from the median but reports all failures", () => {
  const sheet=specimen({board:"Speed",metric:"Completion time"});
  sheet.pairs[0].oya.outcome="fail";
  sheet.pairs[0].peer.wallMs=1;
  sheet.pairs[1].peer.wallMs=2;
  sheet.pairs[2].peer.wallMs=8;
  expect(evaluate(sheet).result).toMatchObject({joint:4,peer:{score:54},oya:{failures:1}});
});
test("CAPTCHA and ordinary challenges remain distinct", () => {
  const sheet=specimen({board:"Website accessibility",fixture:"Authorized landing page",metric:"CAPTCHA rate",peer:"Steel"});
  sheet.pairs[0].peer.outcome="challenge";
  sheet.pairs[1].peer.outcome="captcha";
  expect(evaluate(sheet).result.peer.score).toBe(20);
  sheet.pairs[2].peer.outcome="error";
  expect(()=>evaluate(sheet)).toThrow("Incomplete access");
});
test("percentiles require equally sized batches", () => {
  const sheet=specimen({board:"Infrastructure",fixture:"Cold startup",metric:"P95 latency",peer:"Kernel"});
  expect(evaluate(sheet).result.oya.score).toBe(95);
  sheet.pairs[3].peer.samples.push(100);
  expect(()=>evaluate(sheet)).toThrow("Unequal");
});
for (const [name,fields] of Object.entries({
  "trace reuse":{trace:"1".padStart(64,"0")}, "budget":{calls:31}, "timeout":{wallMs:120001},
  "private fields":{privateNote:"test"}, "quota":{outcome:"quota"}, "fake score":{value:10},
  "version":{version:"another"}, "malformed":{wallMs:"1"},
})) test("reject "+name,()=>{
  const sheet = specimen();
  Object.assign(sheet.pairs[3].peer,fields);
  expect(()=>evaluate(sheet)).toThrow();
});
test("bounded file parser",()=>{
  expect(()=>readSheet("oops")).toThrow("Invalid JSON");
  expect(()=>readSheet("a".repeat(131073))).toThrow("128 KiB");
});

test("equal cost per success stays tied across denominators",()=>{
  const sheet=specimen({board:"Economics",metric:"Cost per success"});
  sheet.pairs.forEach(({oya,peer},i)=>{
    oya.costMicros=i===0?3:2;
    peer.costMicros=oya.costMicros*3;
    oya.outcome=i<1?"pass":"fail";
    peer.outcome=i<3?"pass":"fail";
  });
  expect(evaluate(sheet).result).toMatchObject({delta:0,leader:"tie"});
});

test("P99 is derived solely from samples",()=>{
  const sheet=specimen({board:"Infrastructure",fixture:"Navigation",metric:"P99 latency",peer:"Kernel"});
  expect(requiresValue(sheet.selection)).toBe(false);
  expect(evaluate(sheet).result.peer.score).toBe(99);
  sheet.pairs[0].peer.value=50;
  expect(()=>evaluate(sheet)).toThrow("null");
});

test("blank attempts cannot leak private trace data through partial evidence",()=>{
  const sheet = specimen();
  for (const trace of ["not a hash",{note:"private"}]) {
    Object.assign(sheet.pairs[0].oya,{outcome:null,trace});
    expect(()=>evaluate(sheet)).toThrow("empty trace");
  }
});
