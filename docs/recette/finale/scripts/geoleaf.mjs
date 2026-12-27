// SPDX-License-Identifier: GPL-2.0-or-later
// Opens an exported profile in GeoLeaf: node geoleaf.mjs <folder of profiles> <id> <prefix of the captures>
//   [west,south,east,north] [layer=style,…] [phone]. The profile is served by route interception: nothing is written.
import { createRequire } from "node:module"; import fs from "node:fs"; import path from "node:path"; import os from "node:os";
const require = createRequire(os.homedir() + "/.local/lib/node_modules/@playwright/cli/node_modules/");
const { chromium } = require("playwright-core");
const [root, id, out, box, styles, phone] = process.argv.slice(2);
const browser = await chromium.launch().catch(() => chromium.launch({ channel: "chrome" }));
const page = await (await browser.newContext({ ignoreHTTPSErrors: true, locale: "fr-FR", viewport: phone ? { width: 412, height: 839 } : { width: 1280, height: 860 } })).newPage();
const seen = [];
page.on("console", (m) => ["error", "warning"].includes(m.type()) && seen.push(`${m.type()}: ${m.text().slice(0, 220)}`));
page.on("pageerror", (e) => seen.push(`pageerror: ${e.message}`));
const types = { ".json": "application/json", ".geojson": "application/geo+json", ".svg": "image/svg+xml" };
const config = JSON.parse(fs.readFileSync(os.homedir() + "/dev/projects/geoleaf-js/profiles/geoleaf.config.json", "utf8"));
config.data = { ...(config.data ?? {}), activeProfile: id };
await page.route(/\/profiles\//, (r) => {
  const rel = decodeURIComponent(new URL(r.request().url()).pathname).split("/profiles/").pop();
  if (rel === "geoleaf.config.json") return r.fulfill({ contentType: "application/json", body: JSON.stringify(config) });
  const file = path.join(root, rel);
  if (!fs.existsSync(file)) { seen.push("404 " + rel); return r.fulfill({ status: 404, body: "" }); }
  return r.fulfill({ contentType: types[path.extname(file)] ?? "application/octet-stream", body: fs.readFileSync(file) });
});
await page.goto("https://demo.geoleaf.local.test/");
const ready = () => page.waitForFunction(() => window.GeoLeaf?.Core?.getMap?.()?.getNativeMap?.()?.isStyleLoaded?.(), null, { timeout: 60000 });
await ready(); await page.waitForTimeout(25000);
await page.screenshot({ path: `${out}_ouverture.png` });
if (box) {
  await page.evaluate((b) => GeoLeaf.Core.getMap().getNativeMap().fitBounds([[b[0], b[1]], [b[2], b[3]]], { animate: false, padding: 0 }), box.split(",").map(Number));
  await page.waitForTimeout(4000); await page.screenshot({ path: `${out}_emprise.png` });
}
for (const pair of (styles ?? "").split(",").filter(Boolean)) {
  const [layer, style] = pair.split("=");
  const select = page.locator("select").filter({ has: page.locator(`option[value="${style}"]`) }).first();
  if (await select.count()) { await select.selectOption(style, { force: true }); await page.waitForTimeout(3000); await page.screenshot({ path: `${out}_${style}.png` }); }
  else console.log("style introuvable dans la page", layer, style);
}
const facts = await page.evaluate(() => {
  const m = GeoLeaf.Core.getMap().getNativeMap(), s = m.getStyle();
  return { sources: Object.keys(s.sources), couches: s.layers.length, rendues: m.queryRenderedFeatures().length, zoom: m.getZoom(), titre: document.title };
});
console.log(JSON.stringify({ ...facts, console: [...new Set(seen)].slice(0, 12) }, null, 1));
await browser.close();
