// Local copies of the six provider-published marks keep the report independent of vendor requests.
const MARK_SIZE = 18;
const marks = new Map([
  // https://cdn.prod.website-files.com/68e76a236cc487333075990b/68e76a236cc487333075996a_webclip.png via anchorbrowser.io
  ["anchor", "anchor.png"],
  // https://browser-use.com/favicon-32x32.png
  ["browser-use", "browser-use.png"],
  // https://www.browserbase.com/favicon.svg
  ["browserbase", "browserbase.svg"],
  // https://www.kernel.sh/favicon-96x96.png
  ["kernel", "kernel.png"],
  // https://oyabrowser.com/icon.svg
  ["oya", "oya.svg"],
  // https://steel.dev/brand-kit (standalone logomark)
  ["steel", "steel.svg"],
]);

/** Reserve the same column for new hosts. The adjacent name stays readable without the icon. */
export function ProviderMark({ slug }: { slug: string }) {
  const file = marks.get(slug);
  return <span className="mark" aria-hidden="true">
    {file && <img src={`/providers/${file}`} width={MARK_SIZE} height={MARK_SIZE} alt="" />}
  </span>;
}
