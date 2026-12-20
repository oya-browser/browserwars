// Guard the report's header alignment and comparison control spacing.
import { expect, test } from "bun:test";

test("the study count has no decorative line before it", async () => {
  const css = await Bun.file(new URL("./globals.css", import.meta.url)).text();
  expect(css).not.toMatch(/\.summary::?before\b/);
});

test("comparison arrows sit inside the control and leave the native select clickable", async () => {
  const css = await Bun.file(new URL("./view/scoreboard.css", import.meta.url)).text();
  const custom = css.match(/@media \(forced-colors: none\)\s*\{([\s\S]*?)\n\}/)?.[1];
  expect(custom).toMatch(/\.pickers select\s*\{[^}]*padding-inline-end: 2\.25rem/);
  const arrow = custom.match(/\.pickers label::after\s*\{([^}]*)\}/)?.[1];
  expect(arrow).toContain("inset-inline-end: .75rem");
  expect(arrow).toContain("pointer-events: none");
});
