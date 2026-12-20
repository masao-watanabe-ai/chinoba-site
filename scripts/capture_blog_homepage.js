#!/usr/bin/env node
/* Re-capture the English blog home page for the Featured Essay card (manual; never run by CI).
 *   npm i --no-save playwright      (once, outside the repo is fine)
 *   node scripts/capture_blog_homepage.js
 * Needs `cwebp` (brew install webp). Env: PLAYWRIGHT_CHROMIUM=/path/to/chromium (optional).
 * On any failure the existing image is left untouched. */
const { execFileSync } = require("child_process");
const fs = require("fs"), os = require("os"), path = require("path");
const URL_ = "https://deus-ex-machina-ism.com/en/";
const OUT = path.join(__dirname, "..", "assets", "topics", "blog-homepage-en.webp");
(async () => {
  const tmp = path.join(os.tmpdir(), "blog-homepage-en.png");
  try {
    const { chromium } = require("playwright");
    const b = await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM } : {});
    const p = await b.newPage({ viewport: { width: 1440, height: 810 } });   // 16:9, matches the card media
    await p.goto(URL_, { waitUntil: "networkidle", timeout: 60000 });
    await p.evaluate(() => Promise.all([...document.images].map(i => i.complete ? 0 : new Promise(r => { i.onload = i.onerror = r; }))));
    for (const sel of ['button:has-text("Accept")', 'button:has-text("OK")', '.cmplz-accept', '#cookie-notice-accept']) {
      const el = await p.$(sel); if (el && await el.isVisible()) { await el.click().catch(() => {}); }
    }
    await p.waitForTimeout(800);
    await p.screenshot({ path: tmp });
    await b.close();
    const next = OUT + ".new";
    execFileSync("cwebp", ["-q", "82", "-resize", "1200", "675", tmp, "-o", next], { stdio: "ignore" });
    fs.renameSync(next, OUT);
    console.log("wrote", OUT, fs.statSync(OUT).size, "bytes");
  } catch (e) { console.error("capture failed, keeping existing image:", e.message); process.exit(1); }
})();
