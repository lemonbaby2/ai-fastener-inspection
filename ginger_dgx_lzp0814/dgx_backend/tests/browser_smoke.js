const fs = require("fs");
const path = require("path");
const { chromium } = require("playwright");

const baseUrl = process.argv[2] || "http://192.168.1.217:8877/";
const outputDir = path.resolve(process.argv[3] || path.join(__dirname, "browser-artifacts"));
const expectedCommandOptions = 25;

async function checkViewport(browser, name, viewport) {
  const page = await browser.newPage({ viewport });
  const errors = [];
  page.on("console", (message) => {
    if (message.type() === "error" && !message.text().includes("Failed to load resource")) errors.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => errors.push(`pageerror: ${error.message}`));
  page.on("response", (response) => {
    const pathname = new URL(response.url()).pathname;
    const expectedOfflineApi = pathname.startsWith("/api/") || pathname.startsWith("/robot-api/");
    if (response.status() >= 400 && !response.url().endsWith("/favicon.ico") && !expectedOfflineApi) {
      errors.push(`http ${response.status()}: ${response.url()}`);
    }
  });
  await page.goto(baseUrl, { waitUntil: "domcontentloaded", timeout: 30000 });
  await page.waitForSelector("#runtimeBadge", { state: "visible" });
  await page.click('[data-camera="sence"]');
  await page.waitForFunction(() => document.querySelectorAll("#detectionList > span").length >= 1, null, { timeout: 30000 });
  const visionDetections = await page.locator("#detectionList > span").count();
  await page.screenshot({ path: path.join(outputDir, `${name}-vision-scene.png`), fullPage: true });
  await page.click('[data-view="ai"]');
  await page.waitForFunction((expected) => document.querySelectorAll("#commandPreset option").length === expected, expectedCommandOptions);
  const commandText = await page.locator("#commandPreset").innerText();
  if (/建图|导航|巡航|航点|mapping|navigation|patrol|waypoint/i.test(commandText)) {
    throw new Error(`${name}: removed navigation teaching task is visible`);
  }
  await page.click('[data-view="course"]');
  await page.waitForFunction(() => document.querySelectorAll(".course-week").length === 20);
  await page.selectOption("#courseTrack", "research52");
  await page.waitForFunction(() => document.querySelectorAll(".course-week").length === 52);
  const researchWeeks = await page.locator(".course-week").count();
  await page.screenshot({ path: path.join(outputDir, `${name}-course-52.png`), fullPage: true });
  await page.click('[data-view="fleet"]');
  await page.waitForFunction(() => document.querySelectorAll(".fleet-card").length === 6);
  const state = await page.evaluate(() => ({
    commandOptions: document.querySelectorAll("#commandPreset option").length,
    fleetCards: document.querySelectorAll(".fleet-card").length,
    horizontalOverflow: document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
    runtimeLocked: document.querySelector("#runtimeBadge")?.classList.contains("locked"),
  }));
  state.researchWeeks = researchWeeks;
  state.visionDetections = visionDetections;
  await page.screenshot({ path: path.join(outputDir, `${name}.png`), fullPage: true });
  await page.close();
  if (errors.length) throw new Error(`${name}: ${errors.join(" | ")}`);
  if (state.commandOptions !== expectedCommandOptions || state.researchWeeks !== 52 || state.fleetCards !== 6 || state.visionDetections < 1) {
    throw new Error(`${name}: incomplete UI ${JSON.stringify(state)}`);
  }
  if (state.horizontalOverflow) throw new Error(`${name}: horizontal page overflow`);
  if (!state.runtimeLocked) throw new Error(`${name}: runtime is not locked`);
  return state;
}

(async () => {
  fs.mkdirSync(outputDir, { recursive: true });
  const browser = await chromium.launch({ channel: "msedge", headless: true });
  try {
    const desktop = await checkViewport(browser, "desktop-1440x900", { width: 1440, height: 900 });
    const mobile = await checkViewport(browser, "mobile-390x844", { width: 390, height: 844 });
    console.log(JSON.stringify({ ok: true, baseUrl, desktop, mobile }, null, 2));
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error.stack || error.message);
  process.exit(1);
});
