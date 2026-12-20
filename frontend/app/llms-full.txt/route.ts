// Pre-render /llms-full.txt with each release so discovery needs no backend session.
import { textResponse } from "../discovery";

export const dynamic = "force-static";

/** Serve the published measurements and methods without fetching private evidence. */
export function GET() {
  return textResponse("full");
}
