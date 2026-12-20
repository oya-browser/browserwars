// Decode the PNG header so unsupported card layout or missing artwork fails before deployment.
import { expect, test } from "bun:test";
import { renderPreview } from "./preview";
import { scripts } from "../package.json";

test("the preview renders a 1200 by 630 PNG using only the local report assets", async () => {
  const response = await renderPreview();
  expect(response.headers.get("content-type")).toBe("image/png");
  const png = new DataView(await response.arrayBuffer());
  expect(png.getUint32(0)).toBe(0x89504e47);
  expect(png.getUint32(16)).toBe(1200);
  expect(png.getUint32(20)).toBe(630);
});

test("both production and dev build the public image before Next collects its assets", () => {
  for (const target of ["dev", "build"]) {
    expect(scripts[target]).toBe(`bun --no-env-file scripts/preview.tsx && next ${target}`);
  }
});
