// Run from a built sample frontend. Exercise the app layout without a key or hosted chat.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { basename, dirname } from "node:path";
import { chromium } from "playwright-core";

const sample = basename(dirname(process.cwd()));
const browser = await chromium.launch(
  process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : { channel: "chrome" }
);

try {
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.addInitScript(() => {
    customElements.define("openai-chatkit", class extends HTMLElement {
      setOptions() {}
      setComposerValue({ files }: { files: File[] }) {
        this.dataset.photo = files[0].name;
      }
      focusComposer() {}
    });
  });
  await page.route("**/*", (route) => {
    const { pathname } = new URL(route.request().url());
    if (pathname.endsWith("/chatkit.js")) {
      return route.fulfill({ status: 204 });
    }
    if (pathname === "/support/customer") {
      return route.fulfill({ json: { customer: { name: "Jordan Miles", scenario_date: "2025-10-01" } } });
    }
    if (pathname === "/map") {
      const map = JSON.parse(readFileSync("../backend/app/data/metro_map.json", "utf8"));
      return route.fulfill({ json: { map } });
    }
    if (pathname === "/") return route.fulfill({ path: "dist/index.html" });
    if (pathname.startsWith("/assets/")) return route.fulfill({ path: `dist${pathname}` });
    return route.fulfill({ status: 404 });
  });

  await page.goto("http://localhost/");
  if (sample === "customer-support") await page.getByText("Jordan Miles").waitFor();
  const panels = ["openai-chatkit"];
  if (sample === "metro-map") panels.push(".react-flow");
  if (sample === "news-guide") panels.push("main");

  for (const [width, height] of [[1440, 930], [390, 844]]) {
    await page.setViewportSize({ width, height });
    for (const selector of panels) {
      const panel = page.locator(selector);
      await panel.waitFor({ state: "attached" });
      const box = await panel.boundingBox();
      assert.ok(
        box && box.width >= 160 && box.height >= 240,
        `${sample} ${selector} collapsed at ${width}px (${box?.width} × ${box?.height})`
      );
    }
    if (sample === "metro-map") {
      await page.waitForFunction(() => {
        const map = document.querySelector(".react-flow")?.getBoundingClientRect();
        if (!map) return false;
        const stations = [...document.querySelectorAll(".StationNode")];
        return stations.length > 0 && stations.every((station) => {
          const { left, top, right, bottom } = station.getBoundingClientRect();
          return left >= map.left && top >= map.top && right <= map.right && bottom <= map.bottom;
        });
      });
    }
  }
  if (sample === "customer-support") {
    const chat = page.locator("openai-chatkit");
    await chat.dispatchEvent("chatkit.ready");
    for (const action of ["switch threads", "pick another photo"]) {
      // Finish the first selection last, even if its fetch was cancelled.
      const delayedPhoto = await page.evaluateHandle(() => {
        const fetch = window.fetch;
        const photo = Promise.withResolvers<Response>();
        window.fetch = (url, options) => {
          if (!String(url).includes("tokyo-")) return fetch(url, options);
          window.fetch = fetch;
          return photo.promise;
        };
        return () => {
          if (window.fetch !== fetch) throw new Error("The Tokyo photo was never requested");
          photo.resolve(new Response(new Blob(["Tokyo"], { type: "image/webp" })));
        };
      });
      await page.getByText("Tokyo", { exact: true }).click();
      if (action === "switch threads") {
        const next = page.waitForResponse("**/support/customer?thread_id=next");
        await chat.evaluate((el) => el.dispatchEvent(
          new CustomEvent("chatkit.thread.change", { detail: { threadId: "next" } })
        ));
        await next;
      } else {
        await page.getByText("Paris", { exact: true }).click();
        await page.locator('openai-chatkit[data-photo="Paris.webp"]').waitFor();
      }
      await delayedPhoto.evaluate((finish) => finish());
      const expected = action === "switch threads" ? null : "Paris.webp";
      assert.equal(await chat.getAttribute("data-photo"), expected);
    }
  }
  assert.deepEqual(errors, []);
} finally {
  await browser.close();
}
