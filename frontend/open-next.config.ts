import { defineCloudflareConfig } from "@opennextjs/cloudflare";

// No incremental cache configured yet. Adding one means choosing a Cloudflare resource to hold it
// (KV for eventual consistency, R2 for size, a Durable Object for strong consistency) — a decision
// worth making with a real access pattern in hand rather than by default.
export default defineCloudflareConfig({});
