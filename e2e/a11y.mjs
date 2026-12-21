import { chromium } from "playwright";
import AxeBuilder from "@axe-core/playwright";
const B = "http://localhost:3000", PW = "Demo-Password-2026!";
const browser = await chromium.launch();
const results = [];
const errors = [];
async function page(vp = { width: 1280, height: 900 }) {
  const p = await (await browser.newContext({ viewport: vp })).newPage();
  p.on("pageerror", (e) => errors.push(String(e)));
  return p;
}
async function login(p, email) {
  await p.goto(B + "/login"); await p.fill("#email", email); await p.fill("#password", PW);
  await p.click("button:has-text('Continue')"); await p.waitForURL(/\/app/); await p.waitForTimeout(1500);
}
async function check(p, label) {
  await p.waitForTimeout(1200);
  const r = await new AxeBuilder({ page: p }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  results.push({ label, url: p.url(), violations: r.violations.map((v) => ({ id: v.id, impact: v.impact, help: v.help, nodes: v.nodes.length, sample: v.nodes[0]?.target?.join(" ") })) });
}
const anon = await page();
for (const u of ["/login", "/signup"]) { await anon.goto(B + u); await check(anon, u); }

const c = await page();
await login(c, "church.admin@demo.sanctumsure.example");
await check(c, "church dashboard");
// Session survives a full page reload (refresh cookie), then pages by nav label
await c.reload(); await c.waitForSelector("nav"); const stillIn = c.url().includes("/app");
for (const label of ["Registration", "Documents", "Trustees", "Governance", "Annual Compliance", "Notifications", "Ask about charity rules", "Plan and billing", "Help and Support"]) {
  await c.click(`nav >> text=${label}`); await check(c, label);
}
await c.goto(B + "/app/security"); await check(c, "security");
const d = await page();
await login(d, "denomination.admin@demo.sanctumsure.example");
await check(d, "denomination dashboard");
await d.click("nav >> text=Reports"); await check(d, "denomination reports");
const a = await page();
await login(a, "platform.admin@demo.sanctumsure.example");
await a.click("nav >> text=Platform administration"); await check(a, "platform admin");
await a.click("nav >> text=Regulatory rules"); await check(a, "regulatory rules");
const m = await page({ width: 390, height: 844 });
await login(m, "church.admin@demo.sanctumsure.example"); await check(m, "mobile dashboard");
// Sign out revokes the session: a reload goes back to login
await c.click("button:has-text('Sign out')"); await c.waitForURL(/\/login/); await c.goto(B + "/app"); await c.waitForTimeout(1500);
console.log(JSON.stringify({ stillIn, afterSignOut: c.url(), errors, results }, null, 1));
await browser.close();
