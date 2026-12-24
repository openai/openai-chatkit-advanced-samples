import assert from "node:assert/strict";
import { test, type TestContext } from "node:test";
import { setImmediate } from "node:timers/promises";
import { runnerImport } from "vite";
import type { CustomerProfile } from "../src/hooks/useCustomerContext";

const { module: { createProfileLoader } } = await runnerImport<
  typeof import("../src/hooks/useCustomerContext")
>("./src/hooks/useCustomerContext.ts");

function profile(name: string): CustomerProfile {
  return {
    name,
    customer_id: "test",
    scenario_date: "2025-10-01",
    loyalty_status: "Gold",
    loyalty_id: "test",
    email: "test@example.com",
    phone: "",
    home_airport: "SFO",
    preferred_routes: [],
    travel_summary: "",
    tier_benefits: [],
    loyalty_progress: {
      current_tier: "Gold",
      next_tier: "Platinum",
      points_earned: 0,
      points_required: 1000,
      segments_flown: 0,
      segments_required: 10,
      renewal_date: "2026-02-01",
    },
    segments: [],
    bags_checked: 0,
    meal_preference: null,
    special_assistance: null,
    timeline: [],
    spotlight: [],
  };
}

const reply = (name: string) => Response.json({ customer: profile(name) });

function trackUpdates(t: TestContext) {
  const display = t.mock.fn<Parameters<typeof createProfileLoader>[1]>();
  const latest = () => display.mock.calls.at(-1)?.arguments[0];
  return { display, latest };
}

test("live updates supersede the initial snapshot without another fetch", async (t) => {
  const pending = Promise.withResolvers<Response>();
  const fetch = t.mock.method(globalThis, "fetch", () => pending.promise);
  const { display, latest } = trackUpdates(t);
  const loader = createProfileLoader("A", display);
  const stop = loader.start();
  loader.setProfile(profile("Wrong thread"), "B");
  assert.equal(latest(), null);
  assert.equal(fetch.mock.calls[0].arguments[1]?.signal?.aborted, false);

  loader.setProfile(profile("First update"), "A");
  loader.setProfile(profile("Latest update"), "A");
  pending.resolve(reply("Old snapshot"));
  await setImmediate();
  assert.equal(latest()?.profile?.name, "Latest update");
  assert.equal(fetch.mock.callCount(), 1);
  stop();
});

for (const next of ["B", null, "A"]) {
  test(`old callbacks stay inactive when opening ${next ?? "the default profile"}`, async (t) => {
    const pending = Promise.withResolvers<Response>();
    const current = Promise.withResolvers<Response>();
    const fetch = t.mock.method(globalThis, "fetch", () => current.promise);
    fetch.mock.mockImplementationOnce(() => pending.promise);
    const { display, latest } = trackUpdates(t);
    const previous = createProfileLoader("A", display);
    const close = previous.start();
    close();

    const stop = createProfileLoader(next, display).start();
    previous.setProfile(profile("Stale"), "A");
    void previous.refresh();
    assert.equal(latest(), null);
    assert.equal(fetch.mock.callCount(), 2);
    current.resolve(reply("Current"));
    await setImmediate();
    pending.reject(new Error("Obsolete failure"));
    await setImmediate();
    assert.equal(latest()?.threadId, next);
    assert.equal(latest()?.profile?.name, "Current");
    stop();
  });
}

test("retry clears an error and only the latest request can finish", async (t) => {
  const pending = Promise.withResolvers<Response>();
  const fetch = t.mock.method(globalThis, "fetch", async () => reply("Recovered"));
  fetch.mock.mockImplementationOnce(async () => new Response(null, { status: 503 }));
  fetch.mock.mockImplementationOnce(() => pending.promise, 1);
  const { display, latest } = trackUpdates(t);
  const loader = createProfileLoader("A", display);
  const stop = loader.start();
  await setImmediate();
  assert.match(latest()?.error ?? "", /503/);
  const older = loader.refresh();
  assert.equal(latest(), null);
  await loader.refresh();
  pending.resolve(reply("Stale"));
  await older;
  assert.equal(latest()?.profile?.name, "Recovered");
  assert.equal(latest()?.error, null);
  stop();
});

test("restarting a load in React Strict Mode discards the first response", async (t) => {
  const first = Promise.withResolvers<Response>();
  const fetch = t.mock.method(globalThis, "fetch", async () => reply("Current"));
  fetch.mock.mockImplementationOnce(() => first.promise);
  const { display, latest } = trackUpdates(t);
  const loader = createProfileLoader("A", display);
  const cleanup = loader.start();
  cleanup();
  const stop = loader.start();
  await setImmediate();
  first.resolve(reply("Stale"));
  await setImmediate();
  assert.equal(latest()?.profile?.name, "Current");
  stop();
});
