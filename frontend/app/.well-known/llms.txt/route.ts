// Pre-render /.well-known/llms.txt with each release so discovery needs no backend session.
import { textResponse } from "../../discovery";

export const dynamic = "force-static";

/** Serve the published study index without fetching private evidence. */
export function GET() {
  return textResponse("index");
}
