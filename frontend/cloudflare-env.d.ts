// The bindings this Worker is given, as types. Keep it in step with the `env` block in
// wrangler.jsonc — nothing checks that they agree except a runtime failure.
declare global {
  interface CloudflareEnv {
    ENVIRONMENT: string;
    /** Service binding to the backend Worker. Internal to Cloudflare; never a public URL. */
    API: Fetcher;
  }
}

export {};
