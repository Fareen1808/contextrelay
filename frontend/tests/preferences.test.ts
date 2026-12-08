import assert from "node:assert/strict";
import test from "node:test";
import { defaults, displaysExternalConsent, fileKind } from "../lib/preferences.ts";

test("file types preserve the parser selection", () => {
  assert.equal(fileKind("export.JSON"), "json");
  assert.equal(fileKind("daily.notes.md"), "text");
  assert.throws(() => fileKind("file.pdf"), /TXT/);
});

test("consent applies to cloud extraction and defaults stay local", () => {
  assert.equal(defaults.provider, "offline");
  assert.equal(displaysExternalConsent(defaults.provider), false);
  assert.equal(displaysExternalConsent("gemini"), true);
  assert.equal(displaysExternalConsent("groq"), true);
});
