// Keep the original five-pair draw reproducible across protocol versions.
/** Each bit of the draw chooses the first side for one pair. Exclude all-one-side orders. */
export const repetitions = 5;
/** Upper bound excludes a single starting side. */
export const maxSeed = 2 ** repetitions - 2;
/** Draw once before collecting traces so the recorded order can be verified. */
export function order(seed: number) {
  if (!Number.isInteger(seed) || seed < 1 || seed > maxSeed) throw Error("Invalid order draw");
  return Array.from({length: repetitions}, (_, index) => (seed >> index) & 1 ? "oya" as const : "peer" as const);
}
