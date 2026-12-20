// Native links keep every section readable and shareable even before JavaScript runs.
import { useEffect, useState } from "react";
import type { Entry } from "../results/client";

// Count a section as current after its heading reaches the upper reading area.
const READING_LINE_PX = 96;

/** History can restore the scroll position but strand Tab in the previous study.
 * Respect restored controls and scroll positions that no longer correspond to the hash. */
export function restoreStudyFocus(doc: Document) {
  const previous = doc.activeElement?.closest(".report > section");
  const target = doc.querySelector<HTMLElement>(".report > section:target");
  if (!previous || !target || previous === target) return;
  const { top, bottom } = target.getBoundingClientRect();
  if (top <= READING_LINE_PX && bottom > READING_LINE_PX) target.focus({ preventScroll: true });
}

/** Observe adjacent sections once. Scrolling updates the index without moving focus or rewriting history. */
function useCurrentStudy(studies: Entry[]) {
  const first = studies[0]?.id ?? "method";
  const [current, setCurrent] = useState(first);
  useEffect(() => {
    if (!("IntersectionObserver" in window)) return;
    const ids = [...studies.map(({ id }) => id), "method"].reverse();
    const sections = ids.map((id) => document.getElementById(id)).filter((s) => s !== null);
    const observer = new IntersectionObserver(() => {
      const active = sections.find((s) => s.getBoundingClientRect().top <= READING_LINE_PX);
      setCurrent(active?.id ?? first);
    }, { rootMargin: `-${READING_LINE_PX}px 0px 0px` });
    sections.forEach((section) => observer.observe(section));
    return () => observer.disconnect();
  }, [studies, first]);
  return current;
}

/** One grouped index links directly to each study and its supporting methodology. */
export function Selector({ studies }: { studies: Entry[] }) {
  const current = useCurrentStudy(studies);
  useEffect(() => {
    const restore = () => restoreStudyFocus(document);
    window.addEventListener("hashchange", restore);
    return () => window.removeEventListener("hashchange", restore);
  }, []);
  const groups = [...new Set(studies.map((s) => s.group))];
  return <nav className="rail" aria-label="Study index">
    {groups.map((group) => <div key={group}>
      <p className="label">{group}</p>
      {studies.filter((s) => s.group === group).map((s) =>
        <a key={s.id} href={`#${s.id}`} aria-current={s.id === current ? "location" : undefined}>
          {s.label}{s.status !== "Measured" && <span>{s.status}</span>}
        </a>)}
    </div>)}
    <a href="#method" aria-current={current === "method" ? "location" : undefined}>Methodology</a>
  </nav>;
}
