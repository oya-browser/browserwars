import { Hono } from "hono";

type Bindings = {
  ENVIRONMENT: string;
};

// Routes are chained rather than declared one at a time on `app`. That is not a style choice:
// the chained expression is what carries every route's path, method and response type, and it is
// what the frontend's client is built from.
const app = new Hono<{ Bindings: Bindings }>()
  // A readiness endpoint the platform can poll, kept apart from any business route so that a
  // health check never depends on application state.
  .get("/health", (c) => c.json({ ok: true, environment: c.env.ENVIRONMENT }))

  .get("/api/hello", (c) =>
    c.json({ message: "Hello from the API.", environment: c.env.ENVIRONMENT }),
  );

/**
 * The shape of this API, as a type.
 *
 * The frontend imports it and builds a client from it, so there is no generated SDK to regenerate
 * and no schema to keep in step. Change a route here and the frontend stops compiling — which is
 * the point of both halves being TypeScript.
 */
export type AppType = typeof app;

export default app;
