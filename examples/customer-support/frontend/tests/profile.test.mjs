import assert from "node:assert/strict";
import { test } from "node:test";
import { setImmediate } from "node:timers/promises";
import { runnerImport } from "vite";

const { module: { createProfileLoader } } = await runnerImport("./src/hooks/useCustomerContext.ts");
const reply = (name) => globalThis.Response.json({ customer: { name } });

test("live updates supersede the initial snapshot without another fetch", async (t) => {
  const pending = Promise.withResolvers();
  const fetch = t.mock.method(globalThis, "fetch", () => pending.promise);
  let result;
  const loader = createProfileLoader("A", (value) => { result = value; });
  const stop = loader.start();
  loader.setProfile({ name: "Wrong thread" }, "B");
  assert.equal(result, null);
  assert.equal(fetch.mock.calls[0].arguments[1].signal.aborted, false);

  loader.setProfile({ name: "First update" }, "A");
  loader.setProfile({ name: "Latest update" }, "A");
  pending.resolve(reply("Old snapshot"));
  await setImmediate();
  assert.equal(result.profile.name, "Latest update");
  assert.equal(fetch.mock.callCount(), 1);
  stop();
});

for (const next of ["B", null, "A"]) {
  test(`old callbacks stay inactive when opening ${next ?? "the default profile"}`, async (t) => {
    const pending = Promise.withResolvers();
    const current = Promise.withResolvers();
    const fetch = t.mock.method(globalThis, "fetch", () => current.promise);
    fetch.mock.mockImplementationOnce(() => pending.promise);
    let result;
    const display = (value) => { result = value; };
    const previous = createProfileLoader("A", display);
    const close = previous.start();
    close();

    const stop = createProfileLoader(next, display).start();
    previous.setProfile({ name: "Stale" }, "A");
    void previous.refresh();
    assert.equal(result, null);
    assert.equal(fetch.mock.callCount(), 2);
    current.resolve(reply("Current"));
    await setImmediate();
    pending.reject(new Error("Obsolete failure"));
    await setImmediate();
    assert.equal(result.threadId, next);
    assert.equal(result.profile.name, "Current");
    stop();
  });
}

test("retry clears an error and only the latest request can finish", async (t) => {
  const pending = Promise.withResolvers();
  const fetch = t.mock.method(globalThis, "fetch", async () => reply("Recovered"));
  fetch.mock.mockImplementationOnce(async () => new globalThis.Response(null, { status: 503 }));
  fetch.mock.mockImplementationOnce(() => pending.promise, 1);
  let result;
  const loader = createProfileLoader("A", (value) => { result = value; });
  const stop = loader.start();
  await setImmediate();
  assert.match(result.error, /503/);
  const older = loader.refresh();
  assert.equal(result, null);
  await loader.refresh();
  pending.resolve(reply("Stale"));
  await older;
  assert.equal(result.profile.name, "Recovered");
  assert.equal(result.error, null);
  stop();
});

test("restarting a load in React Strict Mode discards the first response", async (t) => {
  const first = Promise.withResolvers();
  const fetch = t.mock.method(globalThis, "fetch", async () => reply("Current"));
  fetch.mock.mockImplementationOnce(() => first.promise);
  let result;
  const loader = createProfileLoader("A", (value) => { result = value; });
  const cleanup = loader.start();
  cleanup();
  const stop = loader.start();
  await setImmediate();
  first.resolve(reply("Stale"));
  await setImmediate();
  assert.equal(result.profile.name, "Current");
  stop();
});
