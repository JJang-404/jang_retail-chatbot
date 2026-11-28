// 핵심 덱이 쓰는 다이어그램 4개 + 표지 로고 2개 → 투명 배경 PNG(2.5배). node render_svgs.mjs
// PowerPoint가 SVG를 안정적으로 못 읽어서 build_pptx.py가 이 PNG를 쓴다. Playwright는 app/services/fmc-web에 고정된 것을 쓴다(R-1).
// 글꼴은 HTML 덱과 같게 Freesentation 으로 덮어쓴다(단독 SVG 파일은 대체 글꼴 스택을 속성으로 갖고 있다).
import { createRequire } from 'node:module';
import path from 'node:path';
import fs from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const req = createRequire(path.join(here, '../실습산출물/1주차/app/services/fmc-web/package.json'));
const { chromium } = req('playwright');
const SCALE = 2.5;
const out = path.join(here, 'pptx_assets');
fs.mkdirSync(out, { recursive: true });
let browser;
try { browser = await chromium.launch({ channel: 'chrome' }); } catch { browser = await chromium.launch(); }

// 핵심 덱 5·7·9·2장이 쓰는 4종. arch-roles 는 '하는 일'을 앞에 둔 아키텍처 판.
const DIAGRAMS = ['arch-roles', 'aipath', 'stopflow', 'azure'];
const LOGOS = ['logo-mark', 'logo-wide'];

async function shot(file, name, { font = true } = {}) {
  const svg = fs.readFileSync(file, 'utf8');
  const m = svg.match(/viewBox="0 0 ([\d.]+) ([\d.]+)"/);
  const w = Math.ceil(+m[1]), h = Math.ceil(+m[2]);
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: SCALE });
  const page = await ctx.newPage();
  await page.goto(pathToFileURL(file).href);
  // 단독 SVG 문서에는 <head>가 없다 — 루트 svg 의 font-family 속성을 바꿔 HTML 덱과 같은 글꼴로 맞춘다
  if (font) await page.evaluate(() => document.documentElement.setAttribute('font-family', 'Freesentation, "Apple SD Gothic Neo", sans-serif'));
  await page.evaluate(() => document.querySelectorAll('.pulse').forEach((e) => e.remove()));  // 점 애니메이션 제거(정지 화면에 점이 찍히지 않게)
  await page.screenshot({ path: path.join(out, `${name}.png`), omitBackground: true, clip: { x: 0, y: 0, width: w, height: h } });
  await ctx.close();
  console.log(name, w * SCALE, 'x', h * SCALE);
}

for (const n of DIAGRAMS) await shot(path.join(here, `assets/diagram-${n}.svg`), `diagram-${n}`);
for (const n of LOGOS) await shot(path.join(here, `assets/template/${n}.svg`), n, { font: false });
await browser.close();
