/* Configure the local preview to display the same page controls as production. */
import type { NextConfig } from "next";

const config: NextConfig = {
  devIndicators: false,
  // The preview also opens on the numeric loopback host. Next otherwise blocks its live updates.
  allowedDevOrigins: ["127.0.0.1"],
  // Fail the build on a type error rather than shipping one. The default already does this; it is
  // written down because turning it off is a tempting five-second fix under deadline.
  typescript: { ignoreBuildErrors: false },
};

export default config;
