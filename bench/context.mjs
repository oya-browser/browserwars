// Measure the same synthetic transcript twice without sending any credentials to the UI.
import { createHash } from "node:crypto";

const readIds = ["first", "second", "third"];
const timeoutMs = 20000;
const quotaStatus = 429;
const endpoint = "https://generativelanguage.googleapis.com/v1beta/models/";

/** Content addresses make the exact inputs identifiable without distributing page contents. */
export const hash = text => createHash("sha256").update(text).digest("hex");

function turns(html) {
  return readIds.flatMap(id => [
    { role: "assistant", tool_calls: [{ id, type: "function", function: { name: "analyze_page", arguments: "{}" } }] },
    { role: "tool", tool_call_id: id, content: html },
  ]);
}

/** The unmodified history is frozen as JSON before the real Oya function mutates its copy. */
export function histories(html, trim) {
  const messages = [{ role: "user", content: "Review this synthetic authorization form." }, ...turns(html)];
  const copy = structuredClone(messages);
  trim(copy);
  return [JSON.stringify(messages), JSON.stringify(copy)];
}

async function count(text, { model, key, send }) {
  const res = await send(endpoint + model + ":countTokens", {
    method: "POST", redirect: "error", signal: AbortSignal.timeout(timeoutMs),
    headers: { "Content-Type": "application/json", "x-goog-api-key": key },
    body: JSON.stringify({ contents: [{ role: "user", parts: [{ text }] }] }),
  });
  if (!res.ok) return res.status === quotaStatus ? "quota" : "api";
  const { totalTokens } = await res.json();
  return Number.isSafeInteger(totalTokens) && totalTokens > 0 ? totalTokens : "invalid";
}

/** On a failed count stop sending requests. Neither response text nor errors enter the report. */
export function counter(model, key, send = fetch) {
  if (!/^gemini-[a-z0-9.-]{1,60}$/.test(model)) throw Error("Expected a Gemini model ID");
  let stopped = key ? null : "offline";
  return async text => {
    const result = stopped ?? await count(text, { model, key, send }).catch(() => "network");
    if (typeof result === "string") stopped = result;
    return { chars: Array.from(text).length, sha256: hash(text), tokens: result };
  };
}

/** Only a fixed set of numeric fields, hashes and status codes cross the publishing boundary. */
export async function pair(portal, html, trim, measure) {
  const [before, after] = histories(html, trim);
  return { portal, fixture: hash(html), before: await measure(before), after: await measure(after) };
}
