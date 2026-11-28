// FMC 발표 다이어그램 생성기 — 같은 SVG를 deck(인라인)과 assets/diagram-*.svg(단독)에 쓴다.
// 색은 속성으로 직접 지정(단독 파일에서도 보이도록). 글자는 viewBox 1:1 기준 18px 이상.
const FONT = '-apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo","Malgun Gothic","Noto Sans KR","Segoe UI",sans-serif';
const C = {
  ink: '#1f2429', mute: '#3f4a54', line: '#7a858f', box: '#ffffff', surf: '#e9ecee',
  n1: '#516C8D', n2: '#304163', n3: '#28385E', pale: '#dbe3ee', red: '#a3201a', gray: '#6b7580',
};

const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const stepAttr = (s) => (s ? ` data-step="${s}"` : '');

function svg(name, w, h, body, defs = '', title = '') {
  return `<svg xmlns="http://www.w3.org/2000/svg" class="dg" data-dg="${name}" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" font-family='${FONT}' font-size="18" role="img" aria-label="${esc(title)}">` +
    `<defs><marker id="ah-${name}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#4a545e"/></marker>${defs}</defs>` +
    body + `</svg>`;
}

// node: 상자 + 가운데 정렬 글자. lines = [굵은 줄, 보통 줄, ...]
function node(x, y, w, h, lines, o = {}) {
  const fill = o.fill || C.box, stroke = o.stroke || C.gray, sw = o.sw || 2, tc = o.tc || C.ink, tc2 = o.tc2 || C.mute;
  const dash = o.dash ? ' stroke-dasharray="7 5"' : '';
  const n = lines.length, lh = 24, top = y + h / 2 - ((n - 1) * lh) / 2 + 6;
  const ts = lines.map((t, i) => `<text x="${x + w / 2}" y="${top + i * lh}" text-anchor="middle" fill="${i === 0 ? tc : tc2}" font-weight="${i === 0 ? 700 : 400}">${esc(t)}</text>`).join('');
  return `<g class="node"${stepAttr(o.step)}><rect x="${x}" y="${y}" width="${w}" height="${h}" rx="4" fill="${fill}" stroke="${stroke}" stroke-width="${sw}"${dash}/>${ts}</g>`;
}
function edge(d, o = {}) {
  const id = o.id;
  return `<g class="edge"${stepAttr(o.step)}><path d="${d}" fill="none" stroke="#8a949c" stroke-width="2.5" marker-end="url(#ah-${id})"/><path class="pulse" d="${d}" fill="none" stroke="${C.ink}" stroke-width="4" stroke-linecap="round" stroke-dasharray="1 24"/></g>`;
}
function text(x, y, s, o = {}) {
  return `<text x="${x}" y="${y}" fill="${o.fill || C.ink}" font-weight="${o.bold ? 700 : 400}" text-anchor="${o.anchor || 'start'}"${stepAttr(o.step)}>${esc(s)}</text>`;
}

/* ① 전체 아키텍처 */
export function archDiagram(o = {}) {
  const id = 'arch';
  const W = 1168, H = 500;
  const xs = [0, 242, 484, 726, 968], w = 200, h = 62;
  // roles: 이름 대신 '하는 일'을 앞에 둔다(발표용). 기본은 기존 덱과 같은 라벨.
  const R = o.roles;
  const L = (role, name, orig0, orig1) => (R ? [role, name] : [orig0, orig1]);
  let b = '';
  // row1 (step 0)
  b += node(xs[0], 20, w, h, ['브라우저', '운영자'], { fill: C.surf });
  b += node(xs[1], 20, w, h, L('화면', 'fmc-web :5183', 'fmc-web', 'FC-01 · :5183'));
  b += node(xs[2], 20, w, h, L('사용자 관문 ①', 'api-gateway :18080', 'api-gateway ①', 'FC-02 · :18080'), { sw: 4, stroke: C.ink });
  b += node(xs[3], 20, w, h, L('대화 기록', 'chat-service :8081', 'chat-service', 'FC-03 · :8081'));
  b += node(xs[4], 20, w, h, L('질문 처리', 'fmc-agent :8000', 'fmc-agent', 'FC-04~07 · :8000'));
  for (let i = 0; i < 4; i++) b += edge(`M${xs[i] + w} 51 L${xs[i + 1]} 51`, { id });
  // row2 (step 1)
  b += node(242, 196, w, h, L('데이터 만들기', 'fmc-live :8090', 'fmc-live', 'FC-11 · :8090'), { step: 1 });
  b += node(484, 196, w, h, L('판정', 'fmc-data :8082', 'fmc-data', 'FC-09 · :8082'), { step: 1 });
  b += node(726, 196, w, h, L('모델 관문 ②', 'LiteLLM :14001', 'AI 게이트웨이 ②', 'LiteLLM · :14001'), { step: 1, sw: 4, stroke: C.ink });
  b += node(968, 196, w, h, L('문서 검색', 'retrieval-service :8001', 'retrieval-service', 'FC-08 · :8001'), { step: 1 });
  b += edge('M584 82 L584 196', { id, step: 1 });
  b += edge('M520 82 L520 140 L342 140 L342 196', { id, step: 1 });
  b += edge('M1068 82 L1068 196', { id, step: 1 });
  b += edge('M1010 82 L1010 112 L650 112 L650 196', { id, step: 1 });
  b += edge('M1030 82 L1030 130 L826 130 L826 196', { id, step: 1 });
  // row3 (step 2)
  b += node(0, 196, w, h, L('적재', 'fmc-tracer 배치', 'fmc-tracer', 'FC-10 · 적재 Job'), { step: 2 });
  b += node(242, 330, 442, h, L('데이터베이스(원본·알람·대화)', 'PostgreSQL :15432', 'PostgreSQL :15432 · FC-12', 'bronze · ops · chat'), { step: 2 });
  b += node(726, 330, w, h, L('모델 (이 맥에서)', '생성 · 임베딩', '호스트 Ollama', 'exaone3.5 · bge-m3'), { step: 2, fill: C.surf });
  b += node(968, 330, w, h, L('검색 색인', 'ES · Qdrant', 'ES :19201', 'Qdrant :16335'), { step: 2 });
  b += edge('M584 258 L584 330', { id, step: 2 });
  b += edge('M342 258 L342 330', { id, step: 2 });
  b += edge('M1068 258 L1068 330', { id, step: 2 });
  b += edge('M826 258 L826 330', { id, step: 2 });
  b += edge('M100 258 L100 361 L242 361', { id, step: 2 });
  // row4 (step 3)
  b += node(0, 436, 1168, 50, [R ? '배포 자동화 · 설계(미구현)' : '배포 파이프라인 FC-14 · 설계(미구현)'], { step: 3, dash: true, fill: C.surf });
  return svg(id, W, H, b, '', '전체 아키텍처: 서비스 8개와 플랫폼, 게이트웨이 2종');
}

/* ② 데이터 흐름 */
export function flowDiagram() {
  const id = 'flow';
  const W = 1168, H = 470;
  const xs = [0, 306, 612, 918], w = 250, h = 96;
  let b = '';
  b += node(xs[0], 10, w, h, ['장비 8대', 'EQP-01~08', '센서 11종 · 15초/매']);
  b += node(xs[1], 10, w, h, ['수집 경로', '장비 PC → 통신 → 수집기', 'heartbeat 5·10·5초']);
  b += node(xs[2], 10, w, h, ['fmc-live :8090', '1초마다 적재', '끊김 중엔 스풀 보관']);
  b += node(xs[3], 10, w, h, ['Bronze (PostgreSQL)', 'bronze.trace', 'bronze.heartbeat'], { sw: 4, stroke: C.ink });
  for (let i = 0; i < 3; i++) b += edge(`M${xs[i] + w} 58 L${xs[i + 1]} 58`, { id });
  b += node(xs[0], 190, w, h, ['판정 루프 5초', 'fmc-data · 새 행만 읽기', '경로·값 판정'], { step: 1 });
  b += node(xs[1], 190, w, h, ['ops.alert', '상태가 바뀐 순간만 1행', '+ 메모리 스냅숏'], { step: 1 });
  b += node(xs[2], 190, w, h, ['조회 API', '스냅숏 재사용(TTL 5초)', '에이전트 도구도 같은 값'], { step: 1 });
  b += node(xs[3], 190, w, h, ['화면 · 챗봇', '5초마다 조회', '가상 데이터 표시'], { step: 1 });
  b += edge('M1043 106 L1043 148 L125 148 L125 190', { id, step: 1 });
  for (let i = 0; i < 3; i++) b += edge(`M${xs[i] + w} 238 L${xs[i + 1]} 238`, { id, step: 1 });
  b += text(0, 340, '시각 3종, 서로 다른 일을 담당', { bold: true, step: 2 });
  const tw = 360, tx = [0, 404, 808];
  b += node(tx[0], 356, tw, 84, ['event_ts', '값이 생긴 설비 시계'], { step: 2, fill: C.surf });
  b += node(tx[1], 356, tw, 84, ['received_ts', '수집기가 받은 시각(끊김·지연 기준)'], { step: 2, fill: C.surf });
  b += node(tx[2], 356, tw, 84, ['ingested_ts', 'DB에 넣은 시각(증분 읽기 기준)'], { step: 2, fill: C.surf });
  b += edge(`M${tw} 398 L${tx[1]} 398`, { id, step: 2 });
  b += edge(`M${tx[1] + tw} 398 L${tx[2]} 398`, { id, step: 2 });
  return svg(id, W, H, b, '', '데이터 흐름: 장비에서 Bronze, 판정 루프, 화면까지');
}

/* ③a 판정 — 경로 */
export function judgePathDiagram() {
  const id = 'jpath';
  const W = 1168, H = 450;
  let b = '';
  const x0 = 40, u = 1088 / 7; // 7 단위: 2 + 3 + 2
  b += `<g class="node"><rect x="${x0}" y="20" width="${u * 2}" height="70" fill="#e1e4e7" stroke="${C.gray}" stroke-width="2"/>` +
    text(x0 + u, 50, '정상', { anchor: 'middle', bold: true }) + text(x0 + u, 76, '경과 ≤ ×2', { anchor: 'middle', fill: C.mute }) + '</g>';
  b += `<g class="node"><rect x="${x0 + u * 2}" y="20" width="${u * 3}" height="70" fill="${C.pale}" stroke="${C.n1}" stroke-width="3" stroke-dasharray="8 6"/>` +
    text(x0 + u * 3.5, 50, '지연 · 점선', { anchor: 'middle', bold: true, fill: C.n3 }) + text(x0 + u * 3.5, 76, '경과 > 기대 주기 ×2', { anchor: 'middle', fill: C.mute }) + '</g>';
  b += `<g class="node"><rect x="${x0 + u * 5}" y="20" width="${u * 2}" height="70" fill="${C.n3}" stroke="${C.n3}" stroke-width="3"/>` +
    text(x0 + u * 6, 50, '끊김 · 점멸', { anchor: 'middle', bold: true, fill: '#ffffff' }) + text(x0 + u * 6, 76, '> ×5', { anchor: 'middle', fill: '#ffffff' }) + '</g>';
  b += text(x0, 118, '0', { anchor: 'middle' }) + text(x0 + u * 2, 118, '×2', { anchor: 'middle' }) + text(x0 + u * 5, 118, '×5', { anchor: 'middle' });
  b += text(1128, 118, '경과 시간 = 마지막 신호 이후', { anchor: 'end', fill: C.mute });
  b += `<g class="node" data-step="1"><rect x="40" y="136" width="1088" height="56" fill="${C.pale}" stroke="${C.n1}" stroke-width="3" stroke-dasharray="8 6"/>` +
    text(584, 172, '늦게 도착: (수신 − 발생) 최근 5건 중앙값 > 기대 주기 ×1 → 지연', { anchor: 'middle', bold: true, fill: C.n3 }) + '</g>';
  b += text(40, 236, '원인 구간 지목: 수집기에 가장 가까운 조용한 구간 1개', { bold: true, step: 2 });
  b += node(40, 256, 330, 76, ['장비 PC', '확인 불가(상류 끊김)'], { step: 2, dash: true, fill: C.surf });
  b += node(420, 256, 330, 76, ['통신 LINK', '끊김 · 원인 구간'], { step: 2, fill: C.n3, stroke: C.n3, tc: '#ffffff', tc2: '#ffffff' });
  b += node(800, 256, 328, 76, ['수집기', '정상'], { step: 2 });
  b += edge('M370 294 L420 294', { id, step: 2 });
  b += edge('M750 294 L800 294', { id, step: 2 });
  b += text(40, 372, '복귀 = 정상 신호 2회 연속 · 상태가 바뀐 순간만 ops.alert 1행', { step: 3 });
  b += text(40, 404, 'ok가 아닌 구간은 전부 faults[]로 반환. 상류 끊김에 가려진 구간은 배너 생성 안 함', { step: 3 });
  return svg(id, W, H, b, '', '수집 경로 판정: 2배 지연, 5배 끊김, 늦게 도착, 원인 구간');
}

/* ③b 판정 — 값 */
export function judgeValueDiagram() {
  const id = 'jvalue';
  const W = 1168, H = 450;
  let b = '';
  // 차트 영역
  b += `<rect x="0" y="0" width="740" height="300" fill="#f4f5f6" stroke="#c3c9ce" stroke-width="1.5"/>`;
  b += `<rect x="60" y="85" width="660" height="120" fill="#dfe3e7"/>`;
  b += `<line x1="60" y1="145" x2="720" y2="145" stroke="${C.mute}" stroke-width="2" stroke-dasharray="3 6"/>`;
  b += text(712, 196, '±3σ 띠', { fill: C.mute, anchor: 'end' });
  b += text(712, 168, '기준선 평균 (점선)', { fill: C.mute, anchor: 'end' });
  const vals = [0.4, -0.8, 0.2, -0.3, 0.9, -0.5, 0.1, 0.6, -0.4, 0.3, 0.8, 1.3, 1.9, 2.4, 2.9, 3.4, 3.9, 4.6, 5.2, 5.8, 6.3, 6.9];
  const px = (i) => 84 + i * 30, py = (v) => Math.max(14, 145 - v * 20);
  b += `<polyline points="${vals.map((v, i) => `${px(i)},${py(v)}`).join(' ')}" fill="none" stroke="${C.gray}" stroke-width="2"/>`;
  vals.forEach((v, i) => {
    const out = Math.abs(v) > 3;
    b += `<circle cx="${px(i)}" cy="${py(v)}" r="${out ? 7 : 5}" fill="${out ? C.red : C.gray}"/>`;
  });
  b += `<g data-step="1"><line x1="${px(14)}" y1="40" x2="${px(14)}" y2="270" stroke="${C.red}" stroke-width="3" stroke-dasharray="8 6"/>` +
    text(px(14) - 12, 58, '알람(규칙이 잡음)', { anchor: 'end', fill: C.red, bold: true }) + '</g>';
  b += `<g data-step="1"><path d="M${px(10)} 232 L${px(14)} 232" stroke="${C.ink}" stroke-width="2.5" marker-end="url(#ah-${id})" fill="none"/>` +
    text(px(10) - 6, 238, '웨이퍼마다 ≤1σ씩 누적', { anchor: 'end' }) + '</g>';
  b += text(700, 290, '웨이퍼 →', { anchor: 'end', fill: C.mute });
  // 규칙 패널
  b += node(780, 0, 388, 300, [], { fill: C.box });
  const rules = ['판정 규칙', '① 1개 5σ 단발', '② 2개 4σ 동시', '③ EWMA λ 0.1 · L 5', '④ 연속 규칙(기본 꺼짐)', '원인 8종 코사인 유사도', '0.6 미만 → 분류 불가'];
  rules.forEach((r, i) => { b += text(800, 40 + i * 40, r, { bold: i === 0 || i === 6 }); });
  // 계통
  b += text(0, 340, '센서 계통 5개, 계통마다 규칙·분류·시작 시각·알람을 따로 보유', { bold: true, step: 2 });
  const cx = [0, 238, 476, 714, 952], cw = 216;
  const sy = [['rf', '전압·로드·튜닝·반사파'], ['gas', 'NH3·SiH4 유량'], ['thermal', '히터 온도·출력'], ['vacuum', '압력·APC'], ['oes', '발광 세기']];
  sy.forEach((s, i) => { b += node(cx[i], 356, cw, 76, s, { step: 2, fill: C.surf }); });
  return svg(id, W, H, b, '', '값 판정: 계통별로 판정하고 ±3σ 띠에서 서서히 이탈하면 알람');
}

/* ④ Azure 운영 구성도 + 아이콘 */
const ICONS = {
  aca: `<rect x="5" y="5" width="13" height="13" rx="3"/><rect x="22" y="5" width="13" height="13" rx="3"/><rect x="5" y="22" width="13" height="13" rx="3"/><rect x="22" y="22" width="13" height="13" rx="3" stroke-dasharray="3 2"/>`,
  pg: `<ellipse cx="20" cy="10" rx="13" ry="5"/><path d="M7 10v20c0 3 6 5 13 5s13-2 13-5V10"/><path d="M7 20c0 3 6 5 13 5s13-2 13-5"/>`,
  blob: `<rect x="5" y="6" width="30" height="8" rx="2"/><rect x="5" y="16" width="30" height="8" rx="2"/><rect x="5" y="26" width="30" height="8" rx="2"/><circle cx="10" cy="10" r="1.5"/><circle cx="10" cy="20" r="1.5"/><circle cx="10" cy="30" r="1.5"/>`,
  acr: `<path d="M20 4l15 8v16l-15 8-15-8V12z"/><path d="M5 12l15 8 15-8M20 20v16"/>`,
  aoai: `<circle cx="20" cy="20" r="5"/><ellipse cx="20" cy="20" rx="14" ry="6"/><ellipse cx="20" cy="20" rx="14" ry="6" transform="rotate(60 20 20)"/><ellipse cx="20" cy="20" rx="14" ry="6" transform="rotate(120 20 20)"/>`,
  redis: `<path d="M20 5l15 7-15 7-15-7z"/><path d="M5 19l15 7 15-7"/><path d="M5 26l15 7 15-7"/>`,
  kv: `<circle cx="13" cy="16" r="8"/><circle cx="13" cy="16" r="2.5"/><path d="M19 21l15 13M28 29l4-4M32 33l4-4"/>`,
  law: `<circle cx="17" cy="17" r="10"/><path d="M25 25l11 11"/><path d="M12 21v-4M17 21v-8M22 21v-6"/>`,
  gha: `<circle cx="8" cy="20" r="4"/><circle cx="32" cy="10" r="4"/><circle cx="32" cy="30" r="4"/><path d="M12 20h8l8-8M20 20l8 8"/>`,
};
function symbols() {
  return Object.entries(ICONS).map(([k, v]) => `<symbol id="ic-${k}" viewBox="0 0 40 40"><g fill="#eef1f4" stroke="#3b4650" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round">${v}</g></symbol>`).join('');
}
function tile(x, y, w, h, icon, label, o = {}) {
  return `<g class="node"${stepAttr(o.step)}><rect x="${x}" y="${y}" width="${w}" height="${h}" rx="4" fill="${C.box}" stroke="${C.gray}" stroke-width="2"/>` +
    `<use href="#ic-${icon}" x="${x + 10}" y="${y + (h - 40) / 2}" width="40" height="40"/>` +
    `<text x="${x + 62}" y="${y + h / 2 + 6}" fill="${C.ink}" font-weight="700">${esc(label)}</text></g>`;
}
export function azureDiagram() {
  const id = 'azure';
  const W = 1168, H = 480;
  let b = '';
  b += node(0, 20, 170, 56, ['운영자', '브라우저'], { fill: C.surf });
  b += `<g class="node"><rect x="230" y="10" width="540" height="420" rx="6" fill="#f0f2f4" stroke="${C.ink}" stroke-width="3"/>` +
    `<use href="#ic-aca" x="244" y="18" width="36" height="36"/>` +
    `<text x="290" y="43" fill="${C.ink}" font-weight="700">cae-fmc-dev · Container Apps 환경</text></g>`;
  const c1 = ['fmc-web', 'api-gateway', 'chat-service', 'fmc-agent', 'retrieval-service'];
  const c2 = ['fmc-data · 상시 1', 'fmc-live · 상시 1', 'LiteLLM(AI 게이트웨이)', 'ES · Qdrant(보류)', 'ingest Job(tracer)'];
  c1.forEach((t, i) => { b += node(250, 70 + i * 70, 240, 48, [t]); });
  c2.forEach((t, i) => { b += node(510, 70 + i * 70, 240, 48, [t], { dash: i === 3, fill: i === 3 ? C.surf : C.box }); });
  b += edge('M170 48 L210 48 L210 94 L250 94', { id });
  // 데이터 서비스
  const tiles = [['pg', 'PostgreSQL 유연 서버'], ['blob', 'Blob · ADLS Gen2'], ['redis', 'Managed Redis'], ['aoai', 'Azure OpenAI'], ['kv', 'Key Vault'], ['law', 'Log Analytics']];
  tiles.forEach(([ic, lb], i) => { b += tile(830, 10 + i * 72, 338, 60, ic, lb, { step: 1 }); });
  b += edge('M770 215 L800 215', { id, step: 1 });
  b += `<path data-step="1" d="M800 40 L800 400" stroke="#8a949c" stroke-width="2.5" fill="none"/>`;
  tiles.forEach((_, i) => { b += edge(`M800 ${40 + i * 72} L830 ${40 + i * 72}`, { id, step: 1 }); });
  // 배포
  b += `<g class="node" data-step="2"><rect x="0" y="190" width="170" height="92" rx="4" fill="${C.box}" stroke="${C.gray}" stroke-width="2"/><use href="#ic-gha" x="65" y="196" width="40" height="40"/>` +
    `<text x="85" y="264" text-anchor="middle" fill="${C.ink}" font-weight="700">GitHub Actions</text></g>`;
  b += `<g class="node" data-step="2"><rect x="0" y="330" width="170" height="104" rx="4" fill="${C.box}" stroke="${C.gray}" stroke-width="2"/><use href="#ic-acr" x="65" y="336" width="40" height="40"/>` +
    `<text x="85" y="394" text-anchor="middle" fill="${C.ink}" font-weight="700">Container</text><text x="85" y="418" text-anchor="middle" fill="${C.ink}" font-weight="700">Registry</text></g>`;
  b += edge('M85 282 L85 330', { id, step: 2 });
  b += edge('M170 382 L230 382', { id, step: 2 });
  b += text(230, 462, '공용 입구는 fmc-web 하나 · 나머지는 내부 ingress · 데이터는 Private Endpoint + 관리 ID', { step: 1 });
  return svg(id, W, H, b, symbols(), 'Azure 운영 구성도(설계): Container Apps 환경과 데이터 서비스');
}

/* ⑤ 배포 경로 */
export function deployDiagram() {
  const id = 'deploy';
  const W = 1168, H = 330;
  const xs = [0, 242, 484, 726, 968], w = 200, h = 86;
  let b = '';
  b += node(xs[0], 20, w, h, ['push → Actions', 'linux/amd64 빌드']);
  b += node(xs[1], 20, w, h, ['OIDC 인증', 'id-fmc-cicd(관리 ID)']);
  b += node(xs[2], 20, w, h, ['ACR 푸시', 'acr-fmc-dev']);
  b += node(xs[3], 20, w, h, ['ACA 리비전', '트래픽 100% 전환']);
  b += node(xs[4], 20, w, h, ['verify_dev', 'S1~S4 미니 세트'], { sw: 4, stroke: C.ink });
  for (let i = 0; i < 4; i++) b += edge(`M${xs[i] + w} 63 L${xs[i + 1]} 63`, { id });
  b += node(968, 196, w, 76, ['성공', '신규 리비전 100%'], { step: 1 });
  b += node(726, 196, w, 76, ['실패', '직전 리비전으로 복귀'], { step: 1, dash: true, fill: C.surf });
  b += edge('M1068 106 L1068 196', { id, step: 1 });
  b += edge('M1010 106 L1010 150 L826 150 L826 196', { id, step: 1 });
  b += node(0, 196, w, 76, ['발표 후', 'azd down'], { step: 2, dash: true, fill: C.surf });
  b += text(0, 312, 'DEV 환경만 · 같은 이미지를 승격하는 전제 · 환경별 차이는 Bicep 파라미터 파일로 분리(설계)', { step: 2 });
  return svg(id, W, H, b, '', '배포 경로: GitHub Actions에서 ACR, Container Apps 리비전, 검증, 롤백');
}

/* ⑥ 질문 1개가 지나가는 길 (AI를 어디에 썼나) */
export function aiPathDiagram() {
  const id = 'aipath';
  const W = 1168, H = 398;
  let b = '';
  b += text(0, 18, '질문 1개가 지나가는 길', { bold: true });
  b += node(0, 133, 150, 54, ['질문'], { fill: C.surf });
  b += node(186, 125, 190, 70, ['종류 고르기', '여기만 모델이 판단']);
  const wk = [
    ['수집 진단', '끊긴 구간을 도구로 읽어 답한다'],
    ['데이터 조회', '질문 → 조회문 → 검사 → 실행'],
    ['문서 설명', '프로토콜 문서를 찾아 인용'],
    ['되묻기', '애매하면 선택지 2개로'],
  ];
  const wy = [36, 100, 164, 228], wc = wy.map((y) => y + 28);
  wk.forEach((t, i) => { b += node(412, wy[i], 330, 56, t, { fill: i === 3 ? C.surf : C.box }); });
  b += edge('M150 160 L186 160', { id });
  wc.forEach((cy) => { b += edge(`M376 160 L394 160 L394 ${cy} L412 ${cy}`, { id }); });
  b += node(790, 97, 150, 62, ['검토', '근거가 맞나']);
  b += node(988, 97, 180, 62, ['답변', '근거를 함께']);
  [0, 1, 2].forEach((i) => { b += edge(`M742 ${wc[i]} L766 ${wc[i]} L766 128 L790 128`, { id }); });
  b += edge('M940 128 L988 128', { id });
  // step 1 — 되돌림과 되묻기 지름길
  b += `<g data-step="1"><path d="M806 97 L806 24 L577 24 L577 36" fill="none" stroke="${C.n1}" stroke-width="2.5" stroke-dasharray="8 6" marker-end="url(#ah-${id})"/></g>`;
  b += text(818, 30, '되돌림 최대 2회', { step: 1, fill: C.n3, bold: true });
  b += `<g data-step="1"><path d="M742 ${wc[3]} L1078 ${wc[3]} L1078 159" fill="none" stroke="#8a949c" stroke-width="2.5" marker-end="url(#ah-${id})"/></g>`;
  // step 2 — 가드레일
  b += text(0, 300, '모델 앞에서 멈추게 한 것 2가지', { bold: true, step: 2 });
  b += node(0, 312, 572, 80, ['근거가 없으면 답하지 않는다', '검색 점수가 기준에 못 미치면 모델을 부르지 않는다'], { step: 2, stroke: C.n2, sw: 3 });
  b += node(596, 312, 572, 80, ['쓰는 요청은 모델 앞에서 막는다', '문장 검사기 + 읽기 전용 계정, 거절까지 5밀리초'], { step: 2, stroke: C.n2, sw: 3 });
  return svg(id, W, H, b, '', '질문 1개가 지나가는 길: 종류 고르기, 네 갈래, 검토, 답변, 가드레일 2가지');
}

/* ⑦ 흐르다 멈추는 길 — 이 발표의 핵심 그림.
   살아 있는 구간은 점이 계속 흐르고, 끊긴 구간 뒤로는 점이 흐르지 않는다. */
export function stopFlowDiagram() {
  const id = 'stopflow';
  const W = 1168, H = 188;
  const xs = [0, 306, 612, 918], w = 250, h = 92, y = 36;
  let b = '';
  b += text(0, 18, '데이터가 지나는 길: 한 구간이 조용해지면 그 뒤로는 아무것도 오지 않음', { bold: true });
  b += node(xs[0], y, w, h, ['장비', '8대 · 센서 11종', '15초마다 한 번']);
  // 끊긴 구간: 짙은 네이비 + 점멸(= 화면 규칙 그대로)
  b += `<g class="node blink"><rect x="${xs[1]}" y="${y}" width="${w}" height="${h}" rx="4" fill="${C.n3}" stroke="${C.n3}" stroke-width="3"/>` +
    text(xs[1] + w / 2, y + 34, '통신', { anchor: 'middle', bold: true, fill: '#ffffff' }) +
    text(xs[1] + w / 2, y + 58, '끊김', { anchor: 'middle', bold: true, fill: '#ffffff' }) +
    text(xs[1] + w / 2, y + 80, '여기서 멈췄다', { anchor: 'middle', fill: '#ffffff' }) + '</g>';
  b += node(xs[2], y, w, h, ['받는 쪽', '확인 불가', '위가 끊겨 알 수 없다'], { dash: true, fill: C.surf });
  b += node(xs[3], y, w, h, ['기록', '이 시간은 비어 있다', '나중에 볼 자료가 없다'], { dash: true, fill: C.surf });
  // 살아 있는 구간 — 점이 흐른다
  b += edge(`M${xs[0] + w} ${y + h / 2} L${xs[1]} ${y + h / 2}`, { id });
  // 끊긴 뒤 — 점선만, 점이 흐르지 않는다
  for (const i of [1, 2]) {
    b += `<path d="M${xs[i] + w} ${y + h / 2} L${xs[i + 1]} ${y + h / 2}" fill="none" stroke="#b4bcc3" stroke-width="2.5" stroke-dasharray="6 7" marker-end="url(#ah-${id})"/>`;
  }
  b += text(0, 180, '점이 흐르는 구간은 데이터가 오고 있는 구간, 끊기면 그 뒤로 점이 멈춤. 화면에서 보는 것이 이 그림', { fill: C.mute });
  return svg(id, W, H, b, '', '데이터가 지나는 길: 장비에서 통신까지는 흐르고, 통신이 끊겨 그 뒤로는 오지 않는다');
}

export const ALL = {
  arch: archDiagram, flow: flowDiagram, 'judge-path': judgePathDiagram, 'judge-value': judgeValueDiagram,
  azure: azureDiagram, deploy: deployDiagram, aipath: aiPathDiagram, stopflow: stopFlowDiagram,
};
