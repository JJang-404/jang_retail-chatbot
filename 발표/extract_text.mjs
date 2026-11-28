// 덱에 보이는 글자만 뽑아 마크다운으로 (AI 티 검사용): node extract_text.mjs [덱.html] [나갈파일.md]
// 다이어그램(svg) 안 글자와 화면 캡처 속 글자는 고정 구역이라 뺀다. 내가 쓴 figcaption 은 넣는다.
import { createRequire } from 'node:module';
import path from 'node:path';
import fs from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const req = createRequire(path.join(here, '../실습산출물/1주차/app/services/fmc-web/package.json'));
const { chromium } = req('playwright');
const deck = process.argv[2] || 'FMC_발표_핵심.html';
const out = process.argv[3] || path.join(here, 'text_dump.md');

let browser;
try { browser = await chromium.launch({ channel: 'chrome' }); } catch { browser = await chromium.launch(); }
const page = await (await browser.newContext({ viewport: { width: 1280, height: 720 } })).newPage();
await page.goto(pathToFileURL(path.join(here, deck)).href);
await page.waitForFunction(() => window.__deck);

const md = await page.evaluate(() => {
  const clean = (s) => s.replace(/\s+/g, ' ').trim();
  const lines = [];
  document.querySelectorAll('#stage .slide').forEach((sl, i) => {
    const c = sl.cloneNode(true);
    c.querySelectorAll('svg, .pno').forEach((e) => e.remove());   // 고정 구역·쪽 번호 제외
    const title = c.querySelector('h1');
    lines.push(`## ${i + 1}. ${title ? clean(title.textContent) : '(제목 없음)'}`);
    if (title) title.remove();
    const msg = c.querySelector('.msg, .cv-sub, .cv-course');
    if (msg) { lines.push(clean(msg.textContent)); msg.remove(); }
    c.querySelectorAll('h2').forEach((h) => { lines.push(`### ${clean(h.textContent)}`); h.remove(); });
    c.querySelectorAll('li').forEach((e) => { lines.push(`- ${clean(e.textContent)}`); e.remove(); });
    c.querySelectorAll('.card').forEach((e) => {
      const dd = Array.from(e.querySelectorAll('dd')).map((d) => clean(d.textContent));
      dd.forEach((t) => lines.push(`- ${t}`));
      e.remove();
    });
    c.querySelectorAll('.num').forEach((e) => { lines.push(`- ${clean(e.textContent)}`); e.remove(); });
    c.querySelectorAll('td').forEach((e) => { const t = clean(e.textContent); if (t) lines.push(`- ${t}`); });
    c.querySelectorAll('table, .cards').forEach((e) => e.remove());
    c.querySelectorAll('.callout, .note, figcaption, .legend, .flowline, .phase').forEach((e) => {
      const t = clean(e.textContent); if (t) lines.push(t); e.remove();
    });
    const rest = clean(c.textContent);
    if (rest) lines.push(rest);
    lines.push('');
  });
  return lines.join('\n');
});
await browser.close();
fs.writeFileSync(out, '# 덱에 보이는 글자\n\n' + md);
console.log(out, md.split('\n').length, 'lines');
