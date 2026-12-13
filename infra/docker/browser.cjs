const { chromium } = require("playwright-core");
const fs = require("node:fs/promises");
const path = require("node:path");
const origin = "https://submission.invalid";
const root = "/workspace";
const input = JSON.parse(Buffer.from(process.argv[2], "base64url").toString());
async function run() {
  const browser = await chromium.launch({
    headless: !input.interactive,
    executablePath: input.interactive ? "/usr/bin/chromium" : "/usr/bin/chromium-headless-shell",
    args: ["--disable-dev-shm-usage", "--disable-gpu", "--window-position=0,0", "--window-size=1024,768", ...(input.interactive?["--kiosk"]:[])],
    timeout: 8000,
  });
  try {
    const context = await browser.newContext({
      viewport: {width:input.width,height:input.height}, serviceWorkers:"block",
      acceptDownloads:false,
    });
    let blocked = 0;
    const errors = [];
    await context.route("**/*", async route => {
      const url = new URL(route.request().url());
      try {
        if (url.origin === origin && route.request().method() === "GET") {
          const relative = decodeURIComponent(url.pathname.slice(1)) || "index.html";
          const filename = await fs.realpath(path.resolve(root,relative));
          if (filename.startsWith(root + "/")) {
            const stat = await fs.stat(filename);
            if (stat.isFile() && stat.size <= 8 * 1024 * 1024)
              return route.fulfill({path:filename});
          }
        }
      } catch {}
      blocked++;
      return route.abort("blockedbyclient");
    });
    const page = await context.newPage();
    page.setDefaultTimeout(2500);
    page.on("pageerror", e => { if(errors.length<5) errors.push(e.message.slice(0,200)); });
    await page.goto(origin + "/" + input.path,{waitUntil:"load",timeout:5000});
    if (input.interactive) {
      await page.waitForTimeout(300000);
      return;
    }
    const checks=[];
    for(const step of input.steps) {
      const control = page.locator(step.selector);
      if(step.action === "click") await control.click();
      else if(step.action === "fill") await control.fill(step.value);
      else if(step.action === "expect_text") {
        await control.filter({hasText:step.value}).waitFor({state:"visible"});
      } else throw Error("Unknown action");
      checks.push(step.action);
    }
    const snapshot = await page.evaluate(()=>({
      title: document.title.slice(0,200),
      text: document.body.innerText.slice(0,2500),
      overflow: document.documentElement.scrollWidth > innerWidth,
      controls: Array.from(document.querySelectorAll("a,button,input,textarea,select")).slice(0,25)
        .map(el=>({tag:el.localName, id:el.id.slice(0,80), label:(el.getAttribute("aria-label") || el.labels?.[0]?.innerText || el.innerText || "").slice(0,80)})),
    }));
    console.log(JSON.stringify({checks,blocked,errors,...snapshot}));
  } finally { await browser.close(); }
}
run().catch(e=>{console.error(e.message.slice(0,700));process.exitCode=1;});
