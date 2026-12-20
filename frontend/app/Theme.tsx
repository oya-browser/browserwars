// The colour theme switch: the only control on the page that runs in the browser.
"use client";
import { Icon } from "./Icons";

/** Respect the system preference until the reader chooses a theme. */
export function Theme() {
  function toggle() {
    const root = document.documentElement;
    const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
    root.dataset.theme = dark ? "light" : "dark";
  }
  return <button onClick={toggle} className="theme" title="Switch color theme" aria-label="Switch color theme">
    <Icon name="sun" /><Icon name="moon" /></button>;
}
