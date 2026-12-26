// From a built frontend with its sibling backend installed, run
// node --experimental-strip-types ../../../tests/browser.ts
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createRequire } from "node:module";
import { basename, dirname, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { createInterface } from "node:readline";
import { chromium, type Page } from "playwright-core";

const sample = basename(dirname(process.cwd()));

async function chat(page: Page, type: string, params = {}) {
  return page.locator("openai-chatkit").evaluate(async (el, body) => {
    const url = el.getAttribute("data-api");
    if (!url) throw new Error("Missing ChatKit endpoint");
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    return { status: response.status, body: await response.text() };
  }, { type, params });
}

const browser = await chromium.launch(
  process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : { channel: "chrome" }
);
const python = process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python";
const backend = spawn(python, ["../../../tests/browser_server.py"], {
  cwd: "../backend",
  env: { ...process.env, PYTHONPATH: "." },
  stdio: ["ignore", "pipe", "inherit"],
});

let closeFrontend: (() => Promise<void>) | undefined;
try {
  const lines = createInterface({ input: backend.stdout });
  const { value: target } = await lines[Symbol.asyncIterator]().next();
  assert.ok(target, "Failed to start the sample API");
  // Use the sample's own Vite configuration, including its API proxy.
  process.env.BACKEND_URL = target;
  const vite = createRequire(resolve("package.json")).resolve("vite");
  const { preview } = await import(pathToFileURL(vite).href);
  const frontend = await preview({ preview: { host: "127.0.0.1", port: 0 } });
  closeFrontend = () => frontend.close();
  const url = new URL(frontend.resolvedUrls.local[0]).origin;
  const errors: string[] = [];
  const owner = await browser.newPage();
  const visitor = await browser.newPage();
  for (const page of [owner, visitor]) {
    page.setDefaultTimeout(10000);
    page.on("pageerror", (error) => errors.push(error.message));
    // The hosted widget and external fonts are unnecessary for this offline check.
    await page.route("**/*", (route) => new URL(route.request().url()).origin === url
      ? route.continue()
      : route.fulfill({ status: 204 })
    );
    await page.addInitScript(() => {
      customElements.define("openai-chatkit", class extends HTMLElement {
        setOptions({ api }: { api: { url: string } }) {
          this.dataset.api = api.url;
        }
        async sendUserMessage(message: unknown) {
          this.dataset.message = JSON.stringify(message);
        }
      });
    });
    await page.goto(url);
    await page.waitForSelector("openai-chatkit[data-api]");
    const list = await chat(page, "threads.list");
    assert.deepEqual(JSON.parse(list.body).data, []);
  }

  const result = await chat(owner, "threads.create", {
    input: {
      content: [{ type: "input_text", text: "Synthetic question" }],
      attachments: [],
      inference_options: {},
    },
  });
  assert.equal(result.status, 200);
  assert.match(result.body, /Synthetic reply/);
  const [thread] = JSON.parse((await chat(owner, "threads.list")).body).data;
  const params = { thread_id: thread.id };
  assert.deepEqual(JSON.parse((await chat(visitor, "threads.list")).body).data, []);
  assert.equal((await chat(visitor, "threads.get_by_id", params)).status, 404);
  const cookie = (await owner.context().cookies()).find((item) => item.httpOnly);
  assert.ok(cookie && cookie.sameSite !== "None");

  const chatkit = owner.locator("openai-chatkit");
  if (sample === "cat-lounge" || sample === "customer-support") {
    const path = sample === "cat-lounge" ? `/cats/${thread.id}` : `/support/customer?thread_id=${thread.id}`;
    const request = owner.waitForResponse(url + path);
    await chatkit.evaluate((el, threadId) => el.dispatchEvent(
      new CustomEvent("chatkit.thread.change", { detail: { threadId } })
    ), thread.id);
    assert.equal((await request).status(), 200);
    if (sample === "customer-support") {
      await owner.getByRole("button", { name: "Trips" }).click();
      await owner.getByText("Checked bags").waitFor();
    }
  } else if (sample === "news-guide") {
    const featured = owner.locator("main button h3").first();
    const title = await featured.innerText();
    await featured.click();
    await owner.locator("main h3").filter({ hasText: title }).waitFor();
    await owner.getByText("Back to landing", { exact: false }).click();
  } else if (sample === "metro-map") {
    await chatkit.dispatchEvent("chatkit.ready");
    await owner.locator(".StationNode").first().waitFor();
    await owner.getByRole("button", { name: "Add station", exact: true }).click();
    const dialog = owner.getByRole("dialog");
    const name = "North & <East>";
    await dialog.getByLabel("Station name").fill(name);
    await dialog.getByRole("button", { name: "Add station", exact: true }).click();
    const station = owner.locator(".StationNode").filter({ hasText: name });
    await station.waitFor();
    const lastMessage = async () => JSON.parse((await chatkit.getAttribute("data-message")) ?? "{}");
    const created = await lastMessage();
    await station.click();
    const clicked = await lastMessage();
    for (const message of [created, clicked]) {
      assert.equal(message.text, undefined);
      const tag = message.content.find((part: { type: string }) => part.type === "input_tag");
      assert.equal(tag.id, "north-east");
      assert.equal(tag.text, name);
    }
    assert.equal(created.newThread, true);
    assert.ok(!clicked.newThread);
    const stationNames = await visitor.evaluate(async () => {
      const { map } = await (await fetch("/map")).json();
      return map.stations.map((station: { name: string }) => station.name);
    });
    assert.ok(!stationNames.includes(name));
  }

  await owner.reload();
  await owner.waitForSelector("openai-chatkit[data-api]");
  const restored = await chat(owner, "threads.get_by_id", params);
  assert.equal(restored.status, 200);
  assert.match(restored.body, /Synthetic question/);
  assert.deepEqual(errors, []);
} finally {
  backend.kill();
  await Promise.all([closeFrontend?.(), browser.close()]);
}
