// 截图小工具（CASPER-3 拍修复前后对比图时用）：node shot.mjs <网址> <输出.png> [宽度]
// 整页截图，等网络空闲再拍。先在本目录 npm install && npx playwright install chromium
import { chromium } from "playwright";

const [url, out, width] = process.argv.slice(2);
if (!url || !out) {
  console.error("用法：node shot.mjs <网址> <输出.png> [宽度]");
  process.exit(2);
}
const browser = await chromium.launch({ args: ["--no-sandbox"] });
try {
  const page = await browser.newPage({ viewport: { width: Number(width) || 1280, height: 800 }, deviceScaleFactor: 2 });
  await page.goto(url, { waitUntil: "networkidle", timeout: 30000 });
  await page.screenshot({ path: out, fullPage: true });
  console.log("saved", out);
} finally {
  await browser.close();
}
