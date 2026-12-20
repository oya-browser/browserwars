// Match the Oya site's search, answer and on-demand crawler policy for this public report.
import type { MetadataRoute } from "next";
import { HOME } from "./discovery";

const CRAWLERS = [
  "*", "GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-User", "Claude-SearchBot",
  "PerplexityBot", "Perplexity-User", "Google-Extended", "Applebot-Extended", "CCBot", "cohere-ai",
  "DuckAssistBot", "Meta-ExternalAgent", "Bytespider", "Amazonbot", "MistralAI-User", "Google-CloudVertexBot", "YouBot",
];

/** A matching named crawler group must retain the same exclusions as the wildcard. */
export default function robots(): MetadataRoute.Robots {
  return {
    rules: CRAWLERS.map(userAgent => ({ userAgent, allow: "/", disallow: ["/api/", "/fixtures/"] })),
    sitemap: `${HOME}sitemap.xml`,
  };
}
