// Keep production credentials inside the pinned Wrangler invocations and discard their raw output.
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const DIRECTORIES = new Map([["browserwars-api-prod", "backend"], ["browserwars-web-prod", "frontend"]]);
const COMMAND_TIMEOUT_MS = 120_000;

function run(worker, args, output) {
  const folder = DIRECTORIES.get(worker);
  if (!folder) throw new Error("Unexpected Worker target");
  const cwd = fileURLToPath(new URL(`../${folder}/`, import.meta.url));
  const { GITHUB_TOKEN, ...env } = process.env;
  if (output) env.WRANGLER_OUTPUT_FILE_PATH = output;
  const result = spawnSync("./node_modules/.bin/wrangler", [...args, "--env", "prod", "--name", worker], {
    cwd, timeout: COMMAND_TIMEOUT_MS, encoding: "utf8", env: { ...env, WRANGLER_HIDE_BANNER: "true" },
  });
  if (result.status !== 0) {
    const apiCode = result.stderr?.match(/\[code: (\d+)\]/)?.[1];
    const error = new Error(`${worker} ${args.slice(0, 2).join(" ")} failed (code ${apiCode ?? result.error?.code ?? "unknown"})`);
    error.uncertain = args[0] === "versions" && args[1] === "deploy" && !apiCode;
    throw error;
  }
  return result.stdout;
}

function parse(value) {
  try {
    return JSON.parse(value);
  } catch {
    throw new Error("Invalid structured response from Wrangler");
  }
}

function upload(worker, sha) {
  const dir = mkdtempSync(join(tmpdir(), "browserwars-upload-"));
  const path = join(dir, "receipt.jsonl");
  try {
    run(worker, ["versions", "upload", "--message", sha], path);
    return readFileSync(path, "utf8").trim().split("\n").map(parse);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

/** Use only the uploaded IDs, including during recovery, and reconcile the checked-in website routes. */
export function workers(sha) {
  return {
    status: worker => parse(run(worker, ["deployments", "status", "--json"])),
    upload: worker => upload(worker, sha),
    view: (worker, id) => parse(run(worker, ["versions", "view", id, "--json"])),
    deploy: (worker, id) => run(worker, ["versions", "deploy", id + "@100%", "--yes", "--message", sha]),
    routes: worker => run(worker, ["triggers", "deploy"]),
  };
}
