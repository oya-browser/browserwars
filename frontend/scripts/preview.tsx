// Render the social card at build time using the report's local artwork, with no third-party requests.
import { readFile, writeFile } from "node:fs/promises";
import { ImageResponse } from "next/og";
import { CARD } from "../app/discovery";
import { catalogue } from "../app/results";

const INK = "#11151c";
const BLUE = "#315cf5";
const GUTTER = 72;
const TYPE = 32;
const TITLE = 64;
const LOGO = 48;
const ART = { width: 700, height: 160 };

function artwork(data: string) {
  return `data:image/svg+xml;base64,${data}`;
}

/** Return one stable PNG for Open Graph and Twitter cards, derived from the measured catalogue. */
export async function renderPreview() {
  const [mark, contours] = await Promise.all([
    readFile(new URL("../app/icon.svg", import.meta.url), "base64"),
    readFile(new URL("../public/contours.svg", import.meta.url), "base64"),
  ]);
  const count = catalogue().filter(study => study.status === "Measured").length;
  return new ImageResponse(
    <div style={{
      width: "100%", height: "100%", display: "flex", flexDirection: "column", justifyContent: "space-between",
      backgroundColor: "white", color: INK, padding: GUTTER, fontSize: TYPE,
    }}>
      <img src={artwork(contours)} alt="" {...ART} style={{ position: "absolute", right: 0, top: 0 }} />
      <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
        <img src={artwork(mark)} alt="" width={LOGO} height={LOGO} /> BrowserWars
      </div>
      <div style={{ display: "flex", flexDirection: "column", fontSize: TITLE, letterSpacing: "-2px" }}>
        <div>Agent browser and</div><div>infrastructure benchmarks</div>
      </div>
      <div style={{ display: "flex", justifyContent: "space-between" }}>
        <div style={{ color: BLUE }}>{`${count} studies measured`}</div>
        <div>Built by Oya Browser</div>
      </div>
    </div>, { width: CARD.width, height: CARD.height },
  );
}

// Workers must serve an asset even when the Next route cache is cold.
if (import.meta.main) {
  const response = await renderPreview();
  const image = new Uint8Array(await response.arrayBuffer());
  await writeFile(new URL("../public/preview.png", import.meta.url), image);
}
