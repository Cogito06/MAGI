// 巡检：node scan.mjs <输出目录> <mobile|desktop> <crawl 0|1> <网址...>
// 每页：整页截图、控制台报错、加载失败的请求、横向溢出（超出屏幕的元素）。结果写 <输出目录>/result.json。
// 先在本目录 npm install && npx playwright install chromium
import { chromium, devices } from "playwright";
import fs from "node:fs";

const [out, device, crawl, ...urls] = process.argv.slice(2);
fs.mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ args: ["--no-sandbox"] });
const ctx = await browser.newContext(device === "mobile"
  ? { ...devices["iPhone 13"], deviceScaleFactor: 2 }
  : { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });

let todo = [...urls];
if (crawl === "1" && urls.length) {
  // 从第一页上收集同站的链接，最多 8 页
  const p = await ctx.newPage();
  try {
    await p.goto(urls[0], { waitUntil: "networkidle", timeout: 45000 });
    const origin = new URL(urls[0]).origin;
    const links = await p.$$eval("a[href]", (as) => as.map((a) => a.href));
    for (const l of links) {
      const u = new URL(l);
      if (u.origin !== origin || u.hash || /\.(png|jpg|svg|pdf|zip)$/.test(u.pathname)) continue;
      const clean = u.origin + u.pathname;
      if (!todo.includes(clean)) todo.push(clean);
      if (todo.length >= 8) break;
    }
  } catch (e) { /* 第一页打不开，下面照常记录 */ }
  await p.close();
}

const results = [];
for (const [i, url] of todo.entries()) {
  const page = await ctx.newPage();
  const r = { url, console: [], failed: [], overflow: null, shot: "", error: "" };
  page.on("console", (m) => { if (m.type() === "error") r.console.push(m.text().slice(0, 200)); });
  page.on("pageerror", (e) => r.console.push("页面脚本报错：" + String(e).slice(0, 200)));
  page.on("response", (res) => { if (res.status() >= 400) r.failed.push(res.status() + " " + res.url().slice(0, 160)); });
  try {
    await page.goto(url, { waitUntil: "networkidle", timeout: 45000 });
    await page.waitForTimeout(2500);
    r.overflow = await page.evaluate(() => {
      const W = window.innerWidth;
      const doc = document.documentElement.scrollWidth;
      const bad = [];
      for (const el of document.querySelectorAll("body *")) {
        const b = el.getBoundingClientRect();
        const st = getComputedStyle(el);
        if (!b.width || !b.height || st.visibility === "hidden" || st.display === "none") continue;
        if (b.right > W + 2 || b.left < -2) {
          // 被外层裁掉的（跑马灯、横向滚动条里的）用户看不到，不算溢出
          let clipped = false;
          for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
            const ox = getComputedStyle(p).overflowX;
            if (ox !== "visible") { const pb = p.getBoundingClientRect(); if (pb.right <= W + 2 && pb.left >= -2) { clipped = true; break; } }
          }
          if (clipped) continue;
          // 只记最外层的那个（子元素跟着溢出的不重复记）
          if (bad.some((x) => x.el.contains(el))) continue;
          bad.push({ el, desc: el.tagName.toLowerCase() + (el.className && typeof el.className === "string" ? "." + el.className.trim().split(/\s+/).slice(0, 2).join(".") : ""),
                     text: (el.innerText || "").trim().slice(0, 40), left: Math.round(b.left), right: Math.round(b.right) });
        }
        if (bad.length >= 8) break;
      }
      return { 屏幕宽: W, 页面实际宽: doc, 超出屏幕的元素: bad.map(({ el, ...x }) => x) };
    });
    // 连拍首屏 6 张（每 400 毫秒一张），后面比对哪里在不停变化（闪烁、跳动）
    r.frames = [];
    for (let k = 0; k < 6; k++) {
      const f = `${out}/page-${i + 1}-frame-${k}.png`;
      await page.screenshot({ path: f });
      r.frames.push(f);
      await page.waitForTimeout(400);
    }
    // 慢慢滚到底再回来：滚动时才淡入/才加载的内容，不滚整页截图里是空白
    const total = await page.evaluate(() => document.documentElement.scrollHeight);
    for (let y = 0; y < Math.min(total, 12000); y += 600) {
      await page.evaluate((v) => window.scrollTo(0, v), y);
      await page.waitForTimeout(250);
    }
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.waitForTimeout(800);
    r.shot = `${out}/page-${i + 1}.png`;
    const h = await page.evaluate(() => document.documentElement.scrollHeight);
    await page.screenshot({ path: r.shot, fullPage: h < 8000, });
  } catch (e) {
    r.error = String(e).slice(0, 300);
  }
  r.console = r.console.slice(0, 10);
  r.failed = r.failed.slice(0, 10);
  results.push(r);
  await page.close();
}
fs.writeFileSync(out + "/result.json", JSON.stringify(results, null, 1));
await browser.close();
console.log("done", results.length);
