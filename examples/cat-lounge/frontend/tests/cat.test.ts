import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import { runnerImport } from "vite";
import type { CatStatePayload } from "../src/lib/cat";

const { module: { useAppStore } } = await runnerImport<typeof import("../src/store/useAppStore")>(
  "./src/store/useAppStore.ts"
);
const state = useAppStore.getState;
const cat = (threadId: string, name: string): CatStatePayload => ({
  ...useAppStore.getInitialState().cat,
  threadId,
  name,
});
const reply = (value: CatStatePayload) => Response.json({ cat: value });

afterEach(() => state().setThreadId(null));

test("a name selection supersedes the initial load without a second fetch", async (t) => {
  const load = Promise.withResolvers<Response>();
  const fetch = t.mock.method(globalThis, "fetch", () => load.promise);
  const loading = state().setThreadId("A");
  state().onEffect({
    name: "update_cat_status",
    data: { state: cat("A", "Miso"), flash: "Now called Miso" },
  });
  load.resolve(reply(cat("A", "Unnamed Cat")));
  await loading;

  assert.equal(state().cat.name, "Miso");
  assert.equal(state().flashMessage, "Now called Miso");
  assert.equal(fetch.mock.callCount(), 1);
});

test("switching threads clears the old cat and ignores late messages", async (t) => {
  t.mock.method(globalThis, "fetch", async () => reply(cat("A", "Miso")));
  await state().setThreadId("A");
  const data = { state: state().cat, message: "Meow", flash: "Fed Miso" };
  state().onEffect({ name: "cat_say", data });
  assert.equal(state().speech?.message, "Meow");

  const loading = state().setThreadId("B");
  assert.equal(state().cat.name, "Unnamed Cat");
  state().onEffect({ name: "update_cat_status", data });
  state().onEffect({ name: "cat_say", data });
  await loading;
  assert.equal(state().cat.threadId, "B");
  assert.equal(state().cat.name, "Unnamed Cat");
  assert.equal(state().speech, null);
  assert.equal(state().flashMessage, null);
});

test("an older load stays obsolete even when returning to the same thread", async (t) => {
  const first = Promise.withResolvers<Response>();
  const fetch = t.mock.method(globalThis, "fetch", async () => reply(cat("A", "New")));
  fetch.mock.mockImplementationOnce(() => first.promise);
  const loading = state().setThreadId("A");
  await state().setThreadId("B");
  await state().setThreadId("A");
  first.resolve(reply(cat("A", "Old")));
  await loading;
  assert.equal(state().cat.name, "New");
});
