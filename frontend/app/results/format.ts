// Turns evidence values into the text a table cell shows, the way the benchmark's CLI prints them.

/** What a value the run did not record shows. Never 0: an unmeasured count is not a zero count. */
export const UNMEASURED = "Unmeasured";

const MS_PER_SECOND = 1000;
const USD_DECIMALS = 6;
const MILLISECOND_DIGITS = 3;
const LOCALE = "en-US";

type Maybe = number | null | undefined;

/** Seconds with one decimal ("120.0 s"), as the CLI's native table prints a run's time. */
export const seconds = (ms: Maybe) => (ms == null ? UNMEASURED : `${(ms / MS_PER_SECOND).toFixed(1)} s`);

/** Show the recorded precision of a single attempt separately from rounded study medians. */
export const exactSeconds = (ms: number) => `${(ms / MS_PER_SECOND).toFixed(MILLISECOND_DIGITS)} s`;

/** Milliseconds with thousands separators ("3,351 ms"), as the CLI's script table prints a timing. */
export const millis = (ms: Maybe) => (ms == null ? UNMEASURED : `${ms.toLocaleString(LOCALE)} ms`);

/** A count with thousands separators, or Unmeasured. */
export const count = (n: Maybe) => (n == null ? UNMEASURED : n.toLocaleString(LOCALE));

/** Input + output tokens; either one missing makes the pair Unmeasured rather than half a number. */
export const tokens = (input: Maybe, output: Maybe) =>
  input == null || output == null ? UNMEASURED : `${count(input)} + ${count(output)}`;

/** Dollars to six places, marked partial when a billed part (bandwidth) was not measured. */
export const usd = (value: Maybe, partial = false) =>
  value == null ? UNMEASURED : `$${value.toFixed(USD_DECIMALS)}${partial ? " partial" : ""}`;

/** Words for an outcome the grader or runner recorded; anything else is shown as recorded. */
const REASONS: Record<string, (n: number) => string> = {
  timeout: () => "timed out",
  extraction_failed: (n) => n === 1 ? "extraction failure" : "extraction failures",
  fail: (n) => n === 1 ? "wrong answer" : "wrong answers",
  hosted_site_error: (n) => n === 1 ? "test site error" : "test site errors",
  bridge_output: (n) => n === 1 ? "unreadable runner response" : "unreadable runner responses",
  no_artifact: () => "with no saved workflow",
};

/** The outcome that is not a failure of the run itself: there was nothing to replay. It is listed last. */
const NOT_RUN = "no_artifact";

/**
 * Why runs did not pass, most common first ("7 timed out, 1 wrong answer"). Counts are shown beside the
 * passes so a reader sees every task accounted for, not only the ones that went well.
 */
export function misses(counts: Record<string, number>): string {
  const order = Object.entries(counts).sort(([a, x], [b, y]) =>
    Number(a === NOT_RUN) - Number(b === NOT_RUN) || y - x || (a < b ? -1 : 1));
  return order.map(([reason, n]) => {
    const label = Object.hasOwn(REASONS, reason) ? REASONS[reason](n) : reason.replaceAll("_", " ");
    return `${n} ${label}`;
  }).join(", ") || "None";
}
