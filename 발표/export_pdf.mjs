// FMC_발표_핵심.html → FMC_발표.pdf : node export_pdf.mjs
// 덱은 슬라이드를 겹쳐 두고 한 장만 보이게 하므로(.slide[data-state=active]) 그대로 인쇄하면 1쪽만 나온다.
// 그래서 장마다 화면을 찍고(2배 해상도), 그 그림 11장을 쪽마다 한 장씩 넣은 PDF로 묶는다.
// 글꼴·색·그림이 화면과 글자 하나까지 같다. 움직임(흐르는 점)은 정지 상태로 찍힌다.
// Playwright는 fmc-web/node_modules의 고정 버전을 쓴다(R-1).
import { createRequire } from 'node:module';
import path from 'node:path';
import fs from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const req = createRequire(path.join(here, '../실습산출물/1주차/app/services/fmc-web/package.json'));
const { chromium } = req('playwright');

const SRC = path.join(here, 'FMC_발표_핵심.html');
const OUT = path.join(here, 'FMC_발표.pdf');
const W = 1280, H = 720, SCALE = 2;

const t0 = Date.now();
let browser;
try { browser = await chromium.launch({ channel: 'chrome' }); } catch { browser = await chromium.launch(); }
const page = await browser.newPage({ viewport: { width: W, height: H }, deviceScaleFactor: SCALE });
await page.goto(pathToFileURL(SRC).href, { waitUntil: 'load' });

// 조작 막대를 숨기고, 단계 등장을 모두 끝낸 상태로 둔다(인쇄본에는 전부 보여야 한다).
await page.addStyleTag({ content: '#bar,#ov,#help{display:none!important}' });
const n = await page.evaluate(() => document.querySelectorAll('.slide').length);

const shots = [];
for (let i = 1; i <= n; i++) {
  await page.evaluate((idx) => {
    const ss = [...document.querySelectorAll('.slide')];
    ss.forEach((s, k) => s.setAttribute('data-state', k === idx - 1 ? 'active' : 'after'));
    ss[idx - 1].querySelectorAll('[data-step]').forEach((el) => el.classList.add('on'));
  }, i);
  await page.waitForTimeout(140);
  shots.push('data:image/png;base64,' + (await page.screenshot({ clip: { x: 0, y: 0, width: W, height: H } })).toString('base64'));
}

// 그림 11장을 쪽마다 한 장씩 넣어 PDF로 굽는다.
const html = `<!doctype html><meta charset="utf-8"><style>
@page{size:${W}px ${H}px;margin:0}
html,body{margin:0;padding:0;background:#fff}
img{display:block;width:${W}px;height:${H}px;break-after:page}
img:last-child{break-after:auto}</style>` + shots.map((s) => `<img src="${s}">`).join('');
const p2 = await browser.newPage({ viewport: { width: W, height: H } });
await p2.setContent(html, { waitUntil: 'load' });
await p2.pdf({ path: OUT, width: `${W}px`, height: `${H}px`, printBackground: true, pageRanges: `1-${n}` });
await browser.close();

const kb = Math.round(fs.statSync(OUT).size / 1024);
console.log(`PDF ${n}쪽 · ${kb}KB · ${((Date.now() - t0) / 1000).toFixed(1)}초  →  ${path.basename(OUT)}`);
