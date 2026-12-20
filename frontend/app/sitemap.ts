// Sections, text formats and the www alias share one canonical report.
import type { MetadataRoute } from "next";
import { HOME } from "./discovery";

/** Benchmark run dates do not establish when the page was edited. */
export default function sitemap(): MetadataRoute.Sitemap {
  return [{ url: HOME }];
}
