// Generate a v2 paired plan. Retain the original portal + peer positional arguments.
import { boards, initial, metricsFor, plan } from "../frontend/app/benchmark/index.ts";
const [fixture, peer, name = "Enterprise", metric, engine = initial.engine, build = ""] = process.argv.slice(2);
const board = boards.find(b => b.name === name);
if (fixture === "--list") {
  console.log(JSON.stringify(boards,null,2));
} else if (board && peer && fixture) {
  const selection = {board:name,fixture,peer,engine,build,metric:metric ?? metricsFor(board,fixture)[0].label};
  const sheet = plan(selection);
  if (sheet.settings.model !== "none" && process.env.GEMINI_MODEL) sheet.settings.model = process.env.GEMINI_MODEL;
  console.log(JSON.stringify(sheet,null,2));
} else {
  throw Error("Use bun bench/plan.mjs --list or supply fixture, peer, board, metric, engine and build.");
}
