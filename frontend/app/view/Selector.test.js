// History traversal may restore a destination's scroll position independently of keyboard focus.
import { expect, mock, test } from "bun:test";
import { restoreStudyFocus } from "./Selector";

// Model the browser's hash target and the study owning its active element separately.
function destination(top = 24) {
  const target = { getBoundingClientRect: () => ({ top, bottom: top + 1000 }), focus: mock() };
  const doc = { activeElement: { closest: () => ({}) }, querySelector: () => target };
  return { doc, target };
}

test("history restores the visible destination's Tab order without changing its scroll position", () => {
  const { doc, target } = destination();
  restoreStudyFocus(doc);
  expect(target.focus).toHaveBeenCalledWith({ preventScroll: true });
});

test("a focused control in the restored section keeps focus", () => {
  const { doc, target } = destination();
  doc.activeElement.closest = () => target;
  restoreStudyFocus(doc);
  expect(target.focus).not.toHaveBeenCalled();
});

test("the hash cannot pull focus away from a manually restored scroll position", () => {
  for (const top of [-1400, 600]) {
    const { doc, target } = destination(top);
    restoreStudyFocus(doc);
    expect(target.focus).not.toHaveBeenCalled();
  }
});

test("focus outside the studies and unrelated hash destinations stay untouched", () => {
  const { doc, target } = destination();
  restoreStudyFocus({ ...doc, activeElement: null });
  restoreStudyFocus({ ...doc, querySelector: () => null });
  expect(target.focus).not.toHaveBeenCalled();
});
