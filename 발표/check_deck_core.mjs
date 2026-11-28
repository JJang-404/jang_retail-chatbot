// FMC_발표_핵심.html(10장) 검증: node check_deck_core.mjs  (Playwright는 fmc-web/node_modules의 고정 버전을 쓴다)
// check_deck.mjs 를 핵심 덱에 맞춘 판 — 대상 파일 · 슬라이드 배경(흰색) · 목록 클릭 대상 · 캡처 이름(core-NN.png) · 글꼴 확인이 다르다.
import { createRequire } from 'node:module';
import path from 'node:path';
import fs from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const req = createRequire(path.join(here, '../실습산출물/1주차/app/services/fmc-web/package.json'));
const { chromium } = req('playwright');
const url = pathToFileURL(path.join(here, 'FMC_발표_핵심.html')).href;
fs.mkdirSync(path.join(here, 'screens'), { recursive: true });

const results = [];
const fails = [];
const rec = (name, ok, detail = '') => { results.push({ name, ok, detail }); if (!ok) fails.push(name + ' — ' + detail); console.log((ok ? 'PASS ' : 'FAIL ') + name + (detail ? '  ' + detail : '')); };

let browser;
try { browser = await chromium.launch({ channel: 'chrome' }); } catch { browser = await chromium.launch(); }

// 슬라이드 하나의 레이아웃·대비 검사 (페이지 안에서 실행)
const pageCheck = () => {
  const stage = document.getElementById('stage');
  const sr = stage.getBoundingClientRect();
  const sc = sr.width / 1280;
  const slide = stage.querySelector('.slide[data-state=active]');
  const out = { overflow: [], clip: [], font: [], contrast: [], svgclip: [] };
  const parse = (c) => { const m = c.match(/[\d.]+/g).map(Number); return { r: m[0], g: m[1], b: m[2], a: m[3] === undefined ? 1 : m[3] }; };
  const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); };
  const ratio = (a, b) => { const l1 = lum(a), l2 = lum(b); return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05); };
  const slideBg = { r: 255, g: 255, b: 255, a: 1 };
  // 바탕색: 조상만 보면 표지처럼 '형제 레이어'(사진 덮개·띠) 위에 놓인 글자를 흰 바탕으로 잘못 읽는다.
  // 글자 가운데 점을 덮는 모든 요소를 문서 순서대로 합성해서 실제 바탕을 구한다.
  const htmlBg = (el) => {
    const r = el.getBoundingClientRect();
    const cx = (r.left + r.right) / 2, cy = (r.top + r.bottom) / 2;
    let acc = { r: 255, g: 255, b: 255, a: 1 };
    slide.querySelectorAll('*').forEach((e) => {
      if (e.closest('svg')) return;
      const q = e.getBoundingClientRect();
      if (!(cx >= q.left && cx <= q.right && cy >= q.top && cy <= q.bottom)) return;
      const c = parse(getComputedStyle(e).backgroundColor);
      if (c.a <= 0.01) return;
      acc = { r: c.a * c.r + (1 - c.a) * acc.r, g: c.a * c.g + (1 - c.a) * acc.g, b: c.a * c.b + (1 - c.a) * acc.b, a: 1 };
    });
    return acc;
  };
  // overflow:hidden 조상에 잘리는 요소(표지 사진처럼 일부러 크게 두고 자른 것)는 눈에 보이는 범위만 따진다
  const clipped = (el) => { for (let e = el.parentElement; e && e !== slide.parentElement; e = e.parentElement) { const o = getComputedStyle(e); if (o.overflow !== 'visible' && o.overflowX !== 'visible') return true; } return false; };
  const inStage = (r, what) => {
    if (r.width === 0 && r.height === 0) return;
    if (r.left < sr.left - 1 || r.right > sr.right + 1 || r.top < sr.top - 1 || r.bottom > sr.bottom - 38 + 1)
      out.overflow.push(what + ' ' + [r.left, r.top, r.right, r.bottom].map((v) => Math.round(v)).join(','));
  };
  // HTML 글자
  const walker = document.createTreeWalker(slide, NodeFilter.SHOW_TEXT);
  const seen = new Set();
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const t = n.textContent.trim(); if (!t) continue;
    const el = n.parentElement; if (el.closest('svg')) continue;
    const rg = document.createRange(); rg.selectNodeContents(n);
    const r = rg.getBoundingClientRect();
    inStage(r, 'text "' + t.slice(0, 14) + '"');
    const cs = getComputedStyle(el);
    const fs = parseFloat(cs.fontSize);
    if (fs < 17.95 && !el.closest('.pno') && !el.closest('.tpl-fine')) out.font.push(fs + 'px "' + t.slice(0, 14) + '"');  // 쪽 번호·템플릿 고정 잔글씨(10pt)는 제외
    if (cs.display !== 'inline') {
      const er = el.getBoundingClientRect();
      if (r.right > er.right + 1.5 || r.bottom > er.bottom + 1.5) out.clip.push('"' + t.slice(0, 14) + '" 넘침');
    }
    if (el.scrollWidth > el.clientWidth + 1 && cs.overflow !== 'visible') out.clip.push('"' + t.slice(0, 14) + '" scroll');
    const key = el; if (seen.has(key)) continue; seen.add(key);
    const fg = parse(cs.color); const bg = htmlBg(el);
    const cr = ratio(fg, bg);
    if (cr < 4.5) out.contrast.push(cr.toFixed(2) + ' "' + t.slice(0, 14) + '"');
  }
  // 이미지·박스
  slide.querySelectorAll('img,figure,table,.callout,.dgwrap,.bar,.stp,.demo,.cols,.stack').forEach((e) => { if (!clipped(e)) inStage(e.getBoundingClientRect(), e.tagName + '.' + e.className); });
  // SVG 글자
  slide.querySelectorAll('svg.dg').forEach((svg) => {
    const vb = svg.viewBox.baseVal; const scale = svg.getBoundingClientRect().width / vb.width;
    const rects = Array.from(svg.querySelectorAll('rect'));
    svg.querySelectorAll('text').forEach((tx) => {
      const t = tx.textContent.trim(); if (!t) return;
      const fsz = parseFloat(getComputedStyle(tx).fontSize) * scale / sc;
      if (fsz < 17.95) out.font.push('svg ' + fsz.toFixed(1) + 'px "' + t.slice(0, 12) + '"');
      const r = tx.getBoundingClientRect();
      inStage(r, 'svgtext "' + t.slice(0, 12) + '"');
      const cx = (r.left + r.right) / 2, cy = (r.top + r.bottom) / 2;
      let bg = null;
      for (const rc of rects) {
        const rr = rc.getBoundingClientRect();
        if (cx >= rr.left && cx <= rr.right && cy >= rr.top && cy <= rr.bottom) {
          const f = rc.getAttribute('fill'); if (f && f !== 'none') bg = parse(getComputedStyle(rc).fill);
        }
      }
      const fg = parse(getComputedStyle(tx).fill);
      const cr = ratio(fg, bg || slideBg);
      if (cr < 4.5) out.contrast.push('svg ' + cr.toFixed(2) + ' "' + t.slice(0, 12) + '"');
      // 상자 안 글자
      const g = tx.closest('g.node');
      if (g) { const rc = g.querySelector('rect'); if (rc) { const rr = rc.getBoundingClientRect(); if (r.left < rr.left - 1 || r.right > rr.right + 1 || r.top < rr.top - 1 || r.bottom > rr.bottom + 1) out.svgclip.push('"' + t.slice(0, 14) + '"'); } }
    });
  });
  out.hscroll = document.documentElement.scrollWidth > window.innerWidth || document.body.scrollWidth > window.innerWidth;
  return out;
};


// 쪽 번호 검사 (페이지 안에서 실행): 슬라이드마다 1개 · 첫 단계부터 보임 · 막대·다른 요소와 안 겹침
const pnoCheck = () => {
  const stage = document.getElementById('stage');
  const sr = stage.getBoundingClientRect();
  const slide = stage.querySelector('.slide[data-state=active]');
  const list = slide.querySelectorAll('.pno');
  if (list.length === 0) return { none: true };
  if (list.length !== 1) return { err: '쪽 번호가 ' + list.length + '개' };
  const p = list[0], cs = getComputedStyle(p), r = p.getBoundingClientRect();
  if (p.hasAttribute('data-step')) return { err: 'data-step 이 붙어 단계로 나타남' };
  if (cs.opacity !== '1' || cs.visibility === 'hidden' || cs.display === 'none') return { err: '첫 단계에서 안 보임' };
  if (r.bottom > sr.bottom - 38 + 1) return { err: '아래 막대와 겹침' };
  if (r.right > sr.right - 1 || r.left < sr.left) return { err: '슬라이드 밖' };
  const hit = [];
  slide.querySelectorAll('p,li,td,th,h1,h2,h3,figure,img,table,svg,.callout,.num,.pan,.card,.stp,.demo,.bar,.phase,.legend,.flowline,.stack,.steps,.sw').forEach((e) => {
    if (e === p || p.contains(e) || e.contains(p)) return;
    const q = e.getBoundingClientRect();
    if (q.width === 0 || q.height === 0) return;
    if (q.left < r.right && q.right > r.left && q.top < r.bottom && q.bottom > r.top) hit.push((e.tagName + '.' + e.className).slice(0, 26));
  });
  return { text: p.textContent.trim(), size: parseFloat(cs.fontSize), hit };
};

const ctx = await browser.newContext({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1 });
const page = await ctx.newPage();
const errors = []; const badReq = [];
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
page.on('pageerror', (e) => errors.push(String(e)));
page.on('request', (r) => { const u = r.url(); if (!u.startsWith('file:') && !u.startsWith('data:')) badReq.push(u); });
await page.goto(url);
await page.waitForFunction(() => window.__deck);
const N = await page.evaluate(() => window.__deck.N);
const maxs = await page.evaluate(() => window.__deck.maxs);
const state = () => page.evaluate(() => { const c = document.getElementById('counter'); return { text: c.textContent, slide: +c.dataset.slide, step: +c.dataset.step, max: +c.dataset.max }; });

// 1) 키보드: 처음부터 끝까지 → 앞으로, 뒤로
await page.keyboard.press('Home');
let s = await state();
rec('Home → 1번', s.slide === 1 && s.step === 0, s.text);
let visited = new Set([1]); let ok = true; let detail = '';
for (let guard = 0; guard < 400; guard++) {
  const before = await state();
  await page.keyboard.press('ArrowRight');
  const after = await state();
  if (after.slide === before.slide && after.step === before.step) { if (before.slide !== N) { ok = false; detail = 'stuck ' + before.text; } break; }
  if (after.slide === before.slide) { if (after.step !== before.step + 1) { ok = false; detail = 'step jump ' + before.text + ' → ' + after.text; break; } }
  else if (after.slide !== before.slide + 1 || before.step !== before.max || after.step !== 0) { ok = false; detail = 'slide jump ' + before.text + ' → ' + after.text; break; }
  const expect = `${after.slide} / ${N}` + (after.max ? ` · 단계 ${after.step}/${after.max}` : '');
  if (after.text !== expect) { ok = false; detail = '카운터 불일치 ' + after.text + ' ≠ ' + expect; break; }
  visited.add(after.slide);
}
rec('→/Space 로 모든 슬라이드·단계 도달, 카운터 일치', ok && visited.size === N, `${visited.size}/${N} ${detail}`);
await page.keyboard.press('Home'); await page.keyboard.press('Space'); s = await state();
rec('Space 도 다음 단계', (s.slide === 1 && s.step === 1) || s.slide === 2, s.text);
await page.keyboard.press('End'); s = await state();
rec('End → 마지막(전 단계 표시)', s.slide === N && s.step === s.max, s.text);
let back = true;
{
  const e0 = await state();                                   // End 직후: 마지막 장, 전 단계
  await page.keyboard.press('ArrowLeft'); const l1 = await state();
  const stepFirst = e0.max > 0 ? (l1.slide === N && l1.step === e0.max - 1) : (l1.slide === N - 1);
  for (let i = 0; i < (l1.slide === N ? l1.step + 1 : 0); i++) await page.keyboard.press('ArrowLeft');
  s = await state();
  rec('← 로 단계 → 이전 슬라이드(전 단계 표시)로 되돌아감', stepFirst && s.slide === N - 1 && s.step === s.max, e0.text + ' → ' + l1.text + ' → ' + s.text);
}
// 버튼
await page.keyboard.press('Home');
await page.click('#next'); s = await state(); const afterNext = s.text;
await page.click('#prev'); s = await state();
rec('이전/다음 버튼', s.slide === 1 && s.step === 0 && afterNext !== s.text, afterNext + ' → ' + s.text);
// 단계 시각 확인: 단계 0에서 step 요소 숨김, 최대에서 표시
await page.evaluate(() => window.__deck.go(6, 0));   // 단계가 남은 장(7번 AI 적용)
const hidden0 = await page.evaluate(() => { const s = document.querySelector('.slide[data-state=active]'); return Array.from(s.querySelectorAll('[data-step]')).filter((e) => !e.classList.contains('on')).length; });
await page.evaluate(() => window.__deck.go(6, window.__deck.maxs[6]));
const hiddenMax = await page.evaluate(() => { const s = document.querySelector('.slide[data-state=active]'); return Array.from(s.querySelectorAll('[data-step]')).filter((e) => !e.classList.contains('on')).length; });
rec('단계 0은 항목 숨김 · 최대 단계는 전부 표시', hidden0 > 0 && hiddenMax === 0, `hidden ${hidden0} → ${hiddenMax}`);
// 2) Esc 목록 / 클릭 이동 / ? 도움말
await page.keyboard.press('Home');
await page.keyboard.press('Escape');
const ovShown = await page.evaluate(() => !document.getElementById('ov').hidden);
const cards = await page.evaluate(() => document.querySelectorAll('#grid button').length);
await page.click('#grid button:nth-child(8)');
s = await state();
const ovHidden = await page.evaluate(() => document.getElementById('ov').hidden);
rec('Esc 목록 열림 · 카드 ' + cards + '개 · 클릭 시 8번으로 이동', ovShown && cards === N && s.slide === 8 && ovHidden, s.text);
await page.keyboard.press('Escape'); await page.keyboard.press('Escape');
rec('Esc 로 목록 닫기', await page.evaluate(() => document.getElementById('ov').hidden));
await page.keyboard.press('Shift+Slash');
const helpShown = await page.evaluate(() => !document.getElementById('help').hidden);
await page.keyboard.press('Escape');
rec('? 단축키 안내 열고 Esc 로 닫기', helpShown && await page.evaluate(() => document.getElementById('help').hidden));


// 3-1) 쪽 번호 — 슬라이드마다 1개, 1부터 차례대로, 첫 단계부터, 겹치지 않음
{
  await page.setViewportSize({ width: 1280, height: 720 });
  const bad = [];
  for (let i = 0; i < N; i++) {
    for (const st of [0, maxs[i]]) {
      await page.evaluate(([i, m]) => window.__deck.go(i, m), [i, st]);
      await page.waitForTimeout(60);
      const r = await page.evaluate(pnoCheck);
      if (i === N - 1) { if (!r.none) bad.push(`#${N}(감사합니다): 쪽 번호가 있으면 안 됨`); continue; }
      if (r.none) { bad.push(`#${i + 1}: 쪽 번호 없음`); continue; }
      if (r.err) { bad.push(`#${i + 1}(단계 ${st}): ${r.err}`); continue; }
      if (r.text !== `${i + 1} / ${N - 1}`) bad.push(`#${i + 1}: "${r.text}" ≠ "${i + 1} / ${N - 1}"`);
      if (r.hit.length) bad.push(`#${i + 1}: ${r.hit.slice(0, 2).join(' , ')} 와 겹침`);
      if (!(r.size >= 12 && r.size <= 15)) bad.push(`#${i + 1}: ${r.size}px`);
    }
  }
  rec('쪽 번호 n / ' + (N - 1) + ' — 1~' + (N - 1) + '장 1개씩·차례대로·첫 단계부터·안 겹침, 마지막 장은 없음', bad.length === 0, bad.slice(0, 4).join(' ; '));
}


// 3-2) 인쇄(@media print) — 조작 막대는 감추고 쪽 번호는 남는다
{
  await page.emulateMedia({ media: 'print' });
  await page.evaluate(() => window.__deck.go(1, 0));
  const r = await page.evaluate(() => {
    const p = document.querySelector('.slide[data-state=active] .pno');
    const cs = getComputedStyle(p);
    return { bar: getComputedStyle(document.getElementById('bar')).display, pno: cs.display, op: cs.opacity, text: p.textContent.trim() };
  });
  await page.emulateMedia({ media: 'screen' });
  rec('인쇄에서 조작 막대는 숨고 쪽 번호는 남음', r.bar === 'none' && r.pno !== 'none' && r.op === '1' && /\d+ \/ \d+/.test(r.text), `bar=${r.bar} pno=${r.pno}/${r.op} "${r.text}"`);
}


// 3-3) 움직임 — "글은 한 번에, 그림은 계속"
{
  await page.setViewportSize({ width: 1280, height: 720 });
  const stepped = maxs.map((m, i) => (m > 0 ? i + 1 : 0)).filter(Boolean);
  rec('단계 등장은 7·8번에만 (나머지 장은 열자마자 전부 보임)', String(stepped) === '7,8', '단계가 있는 장: ' + (stepped.join(', ') || '없음'));

  // 단계 없는 장에서는 막대에 '단계 a/b' 를 쓰지 않는다
  await page.evaluate(() => window.__deck.go(4, 0));
  const c1 = (await state()).text;
  await page.evaluate(() => window.__deck.go(6, 0));
  const c2 = (await state()).text;
  rec("막대의 '단계 a/b' 는 단계가 있는 장에만", !/단계/.test(c1) && /단계/.test(c2), `#5 "${c1}" · #7 "${c2}"`);

  // 다이어그램의 흐르는 점·끊김 점멸은 클릭 없이(단계 0에서) 돌아야 한다
  const motion = [];
  for (const i of [1, 4, 6, 8]) {
    await page.evaluate((i) => window.__deck.go(i, 0), i);
    await page.waitForTimeout(80);
    const r = await page.evaluate(() => {
      const sl = document.querySelector('.slide[data-state=active]');
      const on = (e) => { const cs = getComputedStyle(e); return cs.display !== 'none' && cs.animationName !== 'none' && +cs.animationDuration.replace(/[^\d.]/g, '') > 0 && e.getClientRects().length > 0; };
      return { pulse: Array.from(sl.querySelectorAll('.pulse')).filter(on).length,
               blink: Array.from(sl.querySelectorAll('.blink rect')).filter(on).length };
    });
    if (!r.pulse) motion.push(`#${i + 1} 흐르는 점 0개`);
    if (i === 1 && !r.blink) motion.push('#2 끊김 점멸 없음');
  }
  rec('그림은 클릭 없이 저절로 움직임 (흐르는 점 · 끊김 점멸)', motion.length === 0, motion.join(' ; '));

  // 전환은 짧은 페이드 하나 — 이동·확대 없음
  const tr = await page.evaluate(() => {
    const sl = document.querySelector('.slide[data-state=after]') || document.querySelectorAll('.slide')[0];
    const cs = getComputedStyle(sl);
    return { prop: cs.transitionProperty, dur: cs.transitionDuration, tf: cs.transform };
  });
  rec('슬라이드 전환은 짧은 페이드 하나(이동·확대 없음)', !/transform/.test(tr.prop) && parseFloat(tr.dur) <= 0.3 && (tr.tf === 'none' || /matrix\(1, 0, 0, 1, 0, 0\)/.test(tr.tf)), `${tr.prop} ${tr.dur} ${tr.tf}`);
}

// 3) 레이아웃·글자 크기·대비 (1280×720, 1920×1080), 캡처
for (const [w, h] of [[1280, 720], [1920, 1080]]) {
  await page.setViewportSize({ width: w, height: h });
  let bad = { overflow: [], clip: [], font: [], contrast: [], svgclip: [], hscroll: [] };
  for (let i = 0; i < N; i++) {
    await page.evaluate(([i, m]) => window.__deck.go(i, m), [i, maxs[i]]);
    await page.waitForTimeout(480);
    const r = await page.evaluate(pageCheck);
    for (const k of ['overflow', 'clip', 'font', 'contrast', 'svgclip']) if (r[k].length) bad[k].push(`#${i + 1}: ${r[k].slice(0, 4).join(' | ')}`);
    if (r.hscroll) bad.hscroll.push('#' + (i + 1));
    if (w === 1920) await page.screenshot({ path: path.join(here, 'screens', `core-${String(i + 1).padStart(2, '0')}.png`) });
  }
  rec(`가로 넘침 없음 ${w}×${h}`, bad.hscroll.length === 0, bad.hscroll.join(' '));
  rec(`슬라이드 영역 밖으로 나간 요소 없음 ${w}×${h}`, bad.overflow.length === 0, bad.overflow.slice(0, 6).join(' ; '));
  rec(`글자 잘림 없음 ${w}×${h}`, bad.clip.length === 0 && bad.svgclip.length === 0, [...bad.clip, ...bad.svgclip].slice(0, 6).join(' ; '));
  rec(`본문 글자 ≥18px ${w}×${h}`, bad.font.length === 0, bad.font.slice(0, 6).join(' ; '));
  rec(`글자 대비 ≥4.5:1 ${w}×${h}`, bad.contrast.length === 0, bad.contrast.slice(0, 6).join(' ; '));
}
const fontInfo = await page.evaluate(() => {
  const mk = (w) => { const d = document.createElement('span'); d.textContent = '설비 데이터 수집'; d.style.cssText = 'position:absolute;font-size:60px;font-weight:' + w; document.body.appendChild(d); const r = d.getBoundingClientRect(); return { w: r.width, h: r.height }; };
  const probe = (fam) => { const d = document.createElement('span'); d.textContent = '설비 데이터 수집'; d.style.cssText = 'position:absolute;font-size:60px;font-family:' + fam; document.body.appendChild(d); const r = d.getBoundingClientRect().width; d.remove(); return r; };
  return { has400: document.fonts.check('400 20px Freesentation'), has700: document.fonts.check('700 20px Freesentation'),
    free: probe('Freesentation'), fallback: probe('"Apple SD Gothic Neo"'), w400: mk(400).w, w700: mk(700).w };
});
rec('한글 글꼴 Freesentation 로 그려짐(대체 글꼴과 폭이 다름)', fontInfo.has400 && fontInfo.has700 && Math.abs(fontInfo.free - fontInfo.fallback) > 1,
  `check ${fontInfo.has400}/${fontInfo.has700} · Freesentation ${fontInfo.free.toFixed(1)}px vs AppleSDGothic ${fontInfo.fallback.toFixed(1)}px`);
rec('제목(굵게)과 본문(보통)의 굵기가 실제로 다름', fontInfo.w700 - fontInfo.w400 > 1, `400 ${fontInfo.w400.toFixed(1)}px → 700 ${fontInfo.w700.toFixed(1)}px`);
rec('콘솔 오류 없음', errors.length === 0, errors.slice(0, 3).join(' | '));
rec('외부 요청 없음(오프라인 동작)', badReq.length === 0, badReq.slice(0, 3).join(' '));
const imgs = await page.evaluate(() => Array.from(document.images).map((i) => i.naturalWidth));
rec('이미지 로드', imgs.length > 0 && imgs.every((n) => n > 0), imgs.join(','));
await ctx.close();

// 4) 움직임 줄이기
const rctx = await browser.newContext({ viewport: { width: 1280, height: 720 }, reducedMotion: 'reduce' });
const rp = await rctx.newPage();
await rp.goto(url); await rp.waitForFunction(() => window.__deck);
let rmOk = true, rmDetail = '';
for (let i = 0; i < N; i++) {
  await rp.evaluate((i) => window.__deck.go(i, 0), i);
  const r = await rp.evaluate(() => {
    const s = document.querySelector('.slide[data-state=active]');
    const hid = Array.from(s.querySelectorAll('[data-step]')).filter((e) => getComputedStyle(e).opacity !== '1').length;
    const anim = Array.from(s.querySelectorAll('.pulse')).filter((e) => getComputedStyle(e).display !== 'none').length;
    return { hid, anim, t: document.getElementById('counter').textContent };
  });
  if (r.hid || r.anim || /단계/.test(r.t)) { rmOk = false; rmDetail = `#${i + 1} hidden=${r.hid} anim=${r.anim} ${r.t}`; break; }
}
rec('prefers-reduced-motion: 모든 항목 즉시 표시·애니메이션 없음', rmOk, rmDetail);
await rp.keyboard.press('Home'); await rp.keyboard.press('ArrowRight');
rec('reduced-motion 에서도 → 는 다음 슬라이드', (await rp.evaluate(() => +document.getElementById('counter').dataset.slide)) === 2);
await rctx.close();
await browser.close();

const pass = results.filter((r) => r.ok).length;
console.log(`\n${pass}/${results.length} PASS`);
fs.writeFileSync(path.join(here, 'check_result_core.json'), JSON.stringify({ at: new Date().toISOString(), slides: N, pass, total: results.length, results }, null, 1));
process.exit(fails.length ? 1 : 0);
