// Kernel supplies browser. Resolve only the marked, isolated test tab across contexts.
const matches = [];
for (const ctx of browser.contexts()) {
  for (const tab of ctx.pages()) {
    if (await tab.evaluate(mark => window.name === mark, marker)) matches.push(tab);
  }
}
if (matches.length !== 1) throw Error("Tab mismatch");
const tab = matches[0];
tab.setDefaultTimeout(actionTimeout);
for (const step of steps) {
  const el = tab.locator("xpath=" + step.xpath);
  const actions = new Map([
    ["click", () => el.click()],
    ["fill", () => el.fill(step.value)],
    ["enter", () => el.press("Enter")],
    ["select", () => el.selectOption({ label: step.value })],
  ]);
  const run = actions.get(step.action);
  if (!run) throw Error("Unknown step");
  await run();
  await tab.waitForTimeout(delay);
}
return steps.length;
