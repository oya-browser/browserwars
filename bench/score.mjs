// Read sanitized observations from bounded stdin. Never echo file contents or raw parse errors.
import { evaluate, maxBytes, readSheet } from "../frontend/app/benchmark/index.ts";
import { createHash } from "node:crypto";

async function input() {
  const chunks = [];
  let size = 0;
  for await (const chunk of process.stdin) {
    size += chunk.length;
    if (size > maxBytes) throw Error("Expected at most 128 KiB.");
    chunks.push(chunk);
  }
  return readSheet(Buffer.concat(chunks).toString("utf8"));
}

try {
  const sheet = await input();
  const summary = evaluate(sheet);
  const {pairs,...metadata} = sheet;
  const design = {...metadata, order:pairs.map(pair => pair.first)};
  const lock = createHash("sha256").update(JSON.stringify(design)).digest("hex");
  if (process.argv[2] && lock !== process.argv[2]) throw Error("Protocol differs from the registered SHA-256.");
  console.log(JSON.stringify({lock,...summary},null,2));
} catch (error) {
  console.error(error instanceof TypeError ? "Malformed v2 sheet." : error.message);
  process.exitCode = 1;
}
