// FMC_발표_핵심.html 을 띄워 장마다 모든 요소의 실제 박스(px, 슬라이드 좌상단 기준)를 재서 layout.json 에 쓴다.
// build_pptx.py 가 이 값을 그대로 좌표로 써서 PPTX 를 HTML 과 같은 자리·같은 크기로 만든다(추정 없음).
// 키는 section 부터의 '자식 요소 번호 경로'(예: "2/0/1") — BeautifulSoup 의 요소 자식 순서와 같다.
// node measure_layout.mjs
import { createRequire } from 'node:module';
import path from 'node:path';
import fs from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const req = createRequire(path.join(here, '../실습산출물/1주차/app/services/fmc-web/package.json'));
const { chromium } = req('playwright');

let browser;
try { browser = await chromium.launch({ channel: 'chrome' }); } catch { browser = await chromium.launch(); }
const ctx = await browser.newContext({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1 });
const page = await ctx.newPage();
await page.goto(pathToFileURL(path.join(here, 'FMC_발표_핵심.html')).href);
await page.waitForFunction(() => document.fonts.status === 'loaded');

const data = await page.evaluate(() => {
  const out = [];
  const secs = [...document.querySelectorAll('#stage > section.slide')];
  for (const sec of secs) {
    // 재는 동안만 모든 장을 보이게 한다(숨은 요소는 박스가 0이 된다)
    sec.style.visibility = 'visible';
    sec.style.opacity = '1';
    sec.querySelectorAll('[data-step]').forEach((e) => { e.style.opacity = '1'; e.style.visibility = 'visible'; });
  }
  for (const sec of secs) {
    const base = sec.getBoundingClientRect();
    const boxes = {};
    const walk = (el, p) => {
      const r = el.getBoundingClientRect();
      if (p) boxes[p] = [+(r.left - base.left).toFixed(2), +(r.top - base.top).toFixed(2), +r.width.toFixed(2), +r.height.toFixed(2)];
      [...el.children].forEach((c, i) => walk(c, p === null ? String(i) : `${p}/${i}`));
    };
    walk(sec, null);
    out.push({ title: sec.dataset.title, boxes });
  }
  return out;
});
await browser.close();
fs.writeFileSync(path.join(here, 'layout.json'), JSON.stringify(data));
console.log('slides', data.length, '· boxes', data.reduce((a, s) => a + Object.keys(s.boxes).length, 0));
