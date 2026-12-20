// Keep the preview interactive on the numeric loopback host without allowing extra origins.
import { expect, test } from "bun:test";
import config from "./next.config";

test("only IPv4 loopback supplements the default localhost dev origin", () => {
  expect(config.allowedDevOrigins).toEqual(["127.0.0.1"]);
});
