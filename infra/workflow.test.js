// Guard the GitHub boundary separately from Cloudflare's version-promotion behavior.
import { expect, test } from "bun:test";

const source = await Bun.file(new URL("../.github/workflows/deploy.yml", import.meta.url)).text();
const workflow = Bun.YAML.parse(source);
const { verify, production, indexnow } = workflow.jobs;

test("local and production Next builds keep generated files outside source control", async () => {
  const ignore = await Bun.file(new URL("../.gitignore", import.meta.url)).text();
  const entries = ignore.split(/\r?\n/);
  for (const file of [".next/", ".open-next/", "/frontend/public/preview.png", "/frontend/next-env.d.ts"]) {
    expect(entries).toContain(file);
  }
});

test("both Linux jobs install the same integrity-locked Bun before using it", async () => {
  const lock = await Bun.file(new URL("./ci/package-lock.json", import.meta.url)).json();
  const binary = "node_modules/@oven/bun-linux-x64";
  expect(lock.packages[binary].integrity).toMatch(/^sha512-/);
  for (const job of [verify, production]) {
    const install = job.steps.findIndex(s => s.run?.startsWith("npm ci --prefix infra/ci --ignore-scripts"));
    expect(install).toBeGreaterThan(-1);
    expect(job.steps[install].run).toContain(`infra/ci/${binary}/bin" >> "$GITHUB_PATH"`);
    expect(install).toBeLessThan(job.steps.findIndex(s => s.run?.startsWith("bun install")));
  }
});

test("pull requests verify offline and only a verified push to main can deploy", () => {
  expect(workflow.on).toEqual({ pull_request: null, push: { branches: ["main"] } });
  expect(verify.steps.some(s => s.run === "uv sync --frozen --python 3.12")).toBe(true);
  expect(verify.steps.at(-1).run).toBe("make check");
  expect(production.needs).toBe("verify");
  expect(production.if).toBe("github.repository == 'oya-browser/browserwars' && github.event_name == 'push' && github.ref == 'refs/heads/main'");
  expect(production.environment.name).toBe("production");
  expect(production.concurrency["cancel-in-progress"]).toBe(false);
});

test("only the publish step gets Cloudflare secrets and all actions are immutable", () => {
  expect(workflow.permissions).toEqual({ contents: "read" });
  const steps = Object.values(workflow.jobs).flatMap(job => job.steps);
  const secrets = steps.filter(s => JSON.stringify(s).includes("secrets."));
  expect(secrets.map(s => s.run)).toEqual(["node infra/publish.mjs"]);
  for (const step of steps.filter(s => s.uses)) {
    expect(step.uses).toMatch(/@[a-f0-9]{40}$/);
    if (step.uses.startsWith("actions/checkout@")) expect(step.with["persist-credentials"]).toBe(false);
  }
});

test("only successful uncancelled deployments notify IndexNow and a failure cannot roll them back", () => {
  expect(indexnow.needs).toBe("production");
  expect(indexnow.if).toBe("${{ !cancelled() && needs.production.result == 'success' }}");
  expect(indexnow["continue-on-error"]).toBe(true);
  expect(indexnow["timeout-minutes"]).toBe(5);
  expect(indexnow.permissions).toEqual({ contents: "read" });
  expect(indexnow.steps.filter(step => step.run === "node infra/indexnow.mjs")).toHaveLength(1);
  expect(indexnow.steps.at(-1).if).toBe("failure()");
  expect(indexnow.steps.at(-1).run).toContain("::warning");
  expect(JSON.stringify(indexnow)).not.toMatch(/secrets\.|npm install|npm ci|environment/);
});
