// Pre-render /feed.xml with each release so discovery needs no backend session.
import { feedResponse } from "../discovery";

export const dynamic = "force-static";

/** Serve the published study feed without fetching private evidence. */
export function GET() {
  return feedResponse();
}
