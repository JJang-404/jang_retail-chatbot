// FMC 발표 — 핵심 10장: node build_deck_core.mjs  →  FMC_발표_핵심.html
// 긴 판(34장)은 2026-11-28 삭제했다. 이 11장이 유일한 덱이다. 파이프라인은 _src/diagrams.mjs · deck.css · deck-core.css · deck.js.
// 청중: 같은 과정(AI Native 클라우드 앱 개발 심화과정) 교수님·수강생 — 내 코드를 모른다.
// 틀: 왜 만들었나 → 무엇을 만들었나 → 어떻게 했나 → 어려웠던 것 → 아키텍처 → 결과
// 꼴: 매치업 공통 PPT 템플릿 색·글꼴(_src/deck-core.css). 상태 색(끊김 네이비 / 값 이상 적색)은 화면 규칙 그대로.
// 수치 출처: 발표내용_정본.md 부록 A + 실습산출물/1주차/P4_개발/*_검증.md. 잰 것만 쓰고, 아니면 설계(미구현)·확인 필요로 적는다.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { ALL, archDiagram } from './_src/diagrams.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const read = (p) => fs.readFileSync(path.join(here, p));
const b64 = (p) => 'data:image/jpeg;base64,' + read(p).toString('base64');
const b64png = (p) => 'data:image/jpeg;base64,' + read(p).toString('base64');
const b64svg = (p) => 'data:image/svg+xml;base64,' + read(p).toString('base64');

// 1) 다이어그램 단독 파일(긴 판과 같은 산출물)
fs.mkdirSync(path.join(here, 'assets'), { recursive: true });
// 단독 SVG 파일은 이 덱이 실제로 쓰는 것만 남긴다(나머지는 긴 판에서 쓰던 것).
const KEEP = new Set(['stopflow', 'aipath', 'azure']);
const D = {};
for (const [name, fn] of Object.entries(ALL)) {
  const s = fn();
  D[name] = s;
  if (KEEP.has(name)) fs.writeFileSync(path.join(here, `assets/diagram-${name}.svg`), '<?xml version="1.0" encoding="UTF-8"?>\n' + s + '\n');
}
// 아키텍처는 발표용으로 '하는 일'을 앞에 둔 판을 따로 쓴다
const archRoles = archDiagram({ roles: true });
fs.writeFileSync(path.join(here, 'assets/diagram-arch-roles.svg'), '<?xml version="1.0" encoding="UTF-8"?>\n' + archRoles + '\n');

// 2) 조각
const li = (t, step) => `<li${step ? ` data-step="${step}"` : ''}>${t}</li>`;
const ul = (items, start = 1) => `<ul class="b">${items.map((t, i) => li(t, start + i)).join('')}</ul>`;
const ulp = (items) => `<ul class="b">${items.map((t) => `<li>${t}</li>`).join('')}</ul>`;
const tbl = (heads, rows, o = {}) =>
  `<table class="t${o.cls ? ' ' + o.cls : ''}"><thead><tr>${heads.map((h) => `<th>${h}</th>`).join('')}</tr></thead><tbody>` +
  rows.map((r, i) => `<tr data-step="${(o.start || 1) + i}">${r.map((c) => `<td>${c}</td>`).join('')}</tr>`).join('') + '</tbody></table>';
const tbd = (t = '설계(미구현)') => `<span class="tbd">${t}</span>`;
const num = (v, t, step) => `<div class="num"${step ? ` data-step="${step}"` : ''}><b>${v}</b><span>${t}</span></div>`;
const nums = (items, cls) => `<div class="nums ${cls}">${items.join('')}</div>`;
const pan = (title, items, o = {}) =>
  `<div class="pan${o.off ? ' off' : ''}"${o.step ? ` data-step="${o.step}"` : ''}><h2>${title}</h2>${ulp(items)}</div>`;
const card = (n, prob, fix, learn, step) =>
  `<div class="card"${step ? ` data-step="${step}"` : ''}><b>${n}</b><dl>` +
  `<dt>문제</dt><dd>${prob}</dd><dt>고친 것</dt><dd class="fix">${fix}</dd><dt>배운 것</dt><dd class="learn">${learn}</dd></dl></div>`;
const flow = (items, step) =>
  `<div class="flowline"${step ? ` data-step="${step}"` : ''}>` +
  items.map((t, i) => (i ? `<i>→</i>` : '') + `<span>${t}</span>`).join('') + '</div>';

const LEGEND = `<div class="legend" data-step="7">상태 색<span class="n">끊김</span><span class="d">지연</span><span class="r">값 이상</span><span class="g">정상</span>· 제목·표지의 파랑은 과정 템플릿 색, 상태와 무관</div>`;

const slides = [];
const S = (tag, title, msg, body, o = {}) => slides.push({ tag, title, msg, body, ...o });

/* ── 1 표지 ───────────────────────────────────────────── */
// 매치업 공통 PPT 템플릿 표지(slideLayout1 + slide1)를 그대로 옮긴다. 자리·크기·색은 _src/deck-core.css 주석 참조.
// 템플릿 이미지 3개는 assets/template/ 에 두고 base64 로 넣어 단일 파일을 유지한다.
slides.push({
  cover: true, tag: '표지', title: 'FMC · 설비 데이터 수집 모니터링 코파일럿',
  body: `<div class="cvr">
  <div class="cvr-photo"></div>
  <div class="cvr-veil"></div><div class="cvr-bandbase"></div><div class="cvr-band"></div>
  <p class="cvr-tx cv-course">2026년 산업맞춤 단기직무능력인증과정<b>AI Native 클라우드 앱 개발 심화과정</b></p>
  <h1 class="cvr-tx cv-title">FMC · 설비 데이터<br>수집 모니터링 코파일럿</h1>
  <p class="cvr-tx cv-sub" data-step="1">설비가 데이터를 보내다 멈춘 곳과, 서서히 벗어나는 값을<br>사람 대신 찾아 주는 개인 프로젝트</p>
  <p class="cvr-tx cv-who" data-step="2"><i>강사</i>서경진 교수님 &nbsp; <i>발표자</i>장우정</p>
  <p class="cvr-tx cv-note" data-step="2">${tbd('모든 데이터는 시뮬레이션 · 가상 데이터')}</p>
  </div>`,
});

/* ── 2 왜 이 주제인가 ─────────────────────────────────── */
S('왜 만들었나', '설비 데이터를 모니터링 하는 업무를 데모 프로그램으로 제작',
  '반도체 공장에서 장비 상태를 재서 모으는 업무 담당. 데이터가 끊긴 시간은 아무도 들여다볼 수 없는 상태',
  ul([
    '장비는 돌면서 자기 상태(온도·압력·가스량 같은 값)를 <b>제품 한 장마다</b> 전송',
    '값이 안 오면 장비·중간 통신·받는 쪽 가운데 어디가 멈췄는지 <b>사람이 구간별로 확인</b>',
    '값이 와도 진짜 고장인지 평소 편차인지 <b>그 자리에서 판단 불가</b>',
  ]) +
  `<div class="dgwrap tight">${D.stopflow}</div>` +
  `<div class="callout" data-step="4">끊김은 <b>신호가 “없는” 것</b>이라 시간으로 판정, 값 이상은 서서히 진행해 한 장으로는 탐지 불가.
  사람이 하던 이 두 가지를 자동 판정으로 구현</div>`);

/* ── 3 무엇을 만들었나 ────────────────────────────────── */
S('무엇을 만들었나', '장비 8대의 상태를 한 화면에, 궁금하면 물어보는 창',
  '정상은 색 없이, 문제만 색으로 표시. 데모는 이상 주입 뒤 약 15초 만에 화면 변화 시연',
  `<div class="shotwide">
  <figure><img alt="모니터링 화면 — 통신 끊김 1건과 장비 값 이상 3건이 동시에 표시된 상태" src="${b64('_src/monitor.jpg')}">
  <figcaption>실행 화면 캡처. 통신 끊김 1건(네이비)·장비 값 이상 2건(적색) 동시 표시 · 가상 데이터</figcaption></figure>
  <div>${ul([
    '맨 위: 지금 몇 대가 정상인지, 문제가 난 건마다 <b>한 줄씩</b>',
    '가운데: 장비 8대 목록과, 고른 장비의 설비 그림(이상 난 센서만 적색)',
    '오른쪽: 그렇게 판정한 <b>근거</b>. 센서·값·규칙·권장 조치',
    '다른 화면: 데이터가 지나는 길을 구간별로(멈춘 칸, 그 위가 끊겨 “확인 불가”인 칸)',
    '질문 창: “3번 설비 데이터가 안 와요” → 끊긴 구간·마지막 받은 시각·담당 안내',
    '정상에는 색 미사용. <b>색이 보이는 곳이 볼 곳</b>',
  ])}</div></div>` + LEGEND);

/* ── 4 과정 과제를 어떻게 적용했나 ────────────────────── */
S('과정 과제 적용', 'retail-chatbot과 같은 형식으로, 주제 업무를 기준으로 변경',
  '주차별 프롬프트 → 단계 폴더 → 산출물·검증 기록. 틀은 과제 그대로, 도메인만 변경',
  `<div class="phase">${['P1 기획', 'P2 분석', 'P3 설계', 'P4 개발', 'P5 테스트', 'P6 빌드', 'P7 배포', 'P8 검증']
    .map((t, i) => `<span class="${i < 4 ? 'on' : 'off'}" data-step="${i < 4 ? 1 : 2}">${t}</span>`).join('')}</div>` +
  tbl(['', '과정 과제 (retail-chatbot)', '이 프로젝트 (FMC)'], [
    ['주제', '리테일 상담 챗봇', '반도체 설비 데이터 수집 모니터링'],
    ['서비스', '6개 (화면·관문·대화·카탈로그·에이전트·검색)', '8개. <b>판정</b>·<b>데이터 생성</b> 2개 추가'],
    ['모델', '이 맥의 Ollama를 모델 관문으로 호출', '동일. <b>비용 0원</b>, 클라우드 모델은 기본 꺼짐'],
    ['산출물', '단계 폴더 + 검증 기록 + 산출물 목록', '같은 규칙으로 0~2주차 작성'],
  ], { start: 3 }) +
  nums([
    num('0원', '로컬 전용. 이 맥의 k3d 클러스터와 Ollama만 사용', 7),
    num('0 ~ 2주차', '환경 점검 → 설계·개발 → 품질 기준선. 1주차 프롬프트 21개 중 14개 완료 [집계]', 8),
    num('1,011개', '자동 시험, 실패 0. 서비스 8개 수를 더한 값 [측정 합계]', 9),
  ], 'n3') +
  `<p class="note" data-step="10">진한 칸이 지금까지 수행한 단계. 폴더·산출물 목록·검증 기록까지 규칙이 같아 과제 폴더와 그대로 대조 가능</p>`);

/* ── 5 아키텍처 ───────────────────────────────────────── */
S('아키텍처', '서비스를 “하는 일” 기준으로 분리',
  '브라우저가 들어오는 문과 서비스가 모델을 부르는 문을 분리. 브라우저에서 모델로 가는 직통 경로 없음',
  `<div class="dgwrap">${archRoles}</div>`, { dg: true });

/* ── 6 핵심 결정 ──────────────────────────────────────── */
S('핵심 결정', '이상 여부 판정은 코드가 담당',
  '같은 상황에 같은 답이 나와야 현장 사용 가능. 모델은 판정에서 제외, 판정 결과를 문장으로 푸는 일만 담당',
  flow(['설비 값', '코드가 판정 (규칙·통계)', '근거 (시각·구간·수치)', '모델이 문장으로'], 1) +
  `<div class="cols" style="margin-top:14px">` +
  pan('좋아진 것 <span style="font-weight:400;color:#6E6E6E">[전부 측정값]</span>', [
    '같은 상황에 같은 판정. 원인 구간 맞히기 <b>15/15</b>, 주기 판정 헛알람 <b>0/872</b>',
    '정상 40만 장에 헛알람 <b>2건</b>(합격선 20건 이하) · 이상 8종 모두 탐지',
    '판정 근거를 <b>규칙과 수치 그대로</b> 제시 가능',
    '“지워 줘” 같은 쓰기 요청은 모델 앞에서 차단. <b>5밀리초</b>, 모델·DB 호출 0회',
    '오류 시 <b>판정 문제인지 문장 문제인지</b> 나눠서 수정 가능',
  ], { step: 2 }) +
  pan('대신 못 하는 것', [
    '규칙에 없는 새 이상은 탐지 불가. 원인 8종 밖은 “분류 불가”로 표시',
    '임계값(몇 배 늦으면 끊김, 얼마나 벗어나면 이상)은 <b>사람이 정하고 유지</b>',
    '모델이 판정에 관여하지 않아 애매한 경계는 끝내 사람 몫',
    '질문 <b>종류 고르기</b>는 여전히 모델 담당. 정답률 0.53으로 현재 최대 실패 원인 [측정]',
    '새 규칙 추가는 코드 수정 필요. 화면에서 임계값을 바꾸는 기능은 ' + tbd(),
  ], { off: true, step: 3 }) + '</div>' +
  `<p class="note" data-step="4">과정에서 배운 <b>가드레일</b>을 이 자리에 적용</p>`);

/* ── 7 AI를 어디에 썼나 ───────────────────────────────── */
S('AI 적용', '모델에 맡긴 일은 세 가지',
  '종류 고르기, 조회문 만들기, 문장 쓰기. 과정에서 배운 라우팅 · 조회문 생성(NL2SQL) · 문서 검색(RAG) · 가드레일을 적용',
  `<div class="dgwrap">${D.aipath}</div>` +
  `<p class="note" data-step="3">도구를 <b>동시</b> 호출. 상태와 알람을 같이 읽게 해서 첫 글자까지 11.6초 → <b>0.45~1.18초</b>로 단축 [측정].
  진단은 도구 결과가 오면 <b>코드가 만든 문장을 먼저</b> 출력, 모델 문장은 그 뒤에 연결</p>`,
  { dg: true });

/* ── 8 어려웠던 것 ────────────────────────────────────── */
S('어려웠던 것', '세 번 다시 제작',
  '셋 다 “돌아가기는 하는데 모니터링 같지 않다”는 문제. 고친 뒤 수치 변화 확인',
  `<div class="cards">` +
  card('①', '이상 주입 시 <b>첫 장부터 급변</b>. 실제 설비는 멀쩡하다 서서히 악화',
    '시연용 보정을 지우고, 제품 한 장에 조금씩만 나빠지게 변경',
    '천천히 나빠져야 “연속 몇 장” 규칙이 뜻을 가짐', 1) +
  card('②', '재기동 시 <b>이상이던 구간까지 “정상”으로 학습</b>해 헛알람 25.9%까지 상승',
    '기동 뒤에 들어온 25장으로만 “평소값”을 세우도록 변경',
    '기준을 어느 구간에서 잡느냐가 알고리즘보다 결과를 좌우. 헛알람 <b>0.97% → 0.0%</b>', 2) +
  card('③', '한 장비에 이상이 둘이어도 <b>하나만 표시</b>, 통신 끊김이 값 이상을 가림',
    '센서 계통(가스·온도·압력·전원·발광)마다 따로 판정, 1건마다 한 줄씩 표시',
    '줄여서 보여 주면 가려짐. 전부 띄우고 색으로 구분', 3) + '</div>' +
  `<p class="note" data-step="4">①의 실측값. 1장 −1.27σ(정상 띠 안) → 3장 −3.10σ → <b>5장 −3.76σ에서 첫 알람</b> → 21장 −19.44σ.
  σ는 평소 흔들리는 폭, 숫자는 그 폭의 몇 배를 벗어났는지</p>`);

/* ── 9 클라우드로 옮긴다면 ────────────────────────────── */
S('클라우드 (설계)', '같은 구성을 Azure DEV로 옮기는 설계까지', '',
  `<div class="dgwrap">${D.azure}</div>` +
  `<p class="note" data-step="3">로컬에서 Azure로 옮기면 서비스는 Container Apps, 데이터는 PostgreSQL 유연 서버,
  모델은 Azure OpenAI, 비밀은 Key Vault와 관리 ID(비밀번호 대신 신분증) 사용. 월 비용 USD <b>93.73~229.81</b>(토큰 사용량 제외) ·
  ${tbd('확인 필요')} 리소스 생성 0건 · 배포 0회. 실제 단가는 올려 본 뒤 확인</p>`,
  { dg: true });

/* ── 10 결과·남은 일 ──────────────────────────────────── */
S('결과', '여기까지 나온 수치와 남은 일',
  '숫자는 전부 실행해서 잰 값. 재지 않은 항목은 미측정으로 표기',
  nums([
    num('14.5초', '이상을 넣고 화면에 뜨기까지 [측정 · 합격선 15초]', 1),
    num('5장째', '서서히 나빠지는 값의 첫 알람. 1장째는 아직 정상 띠 안 [측정]', 1),
    num('0.0%', '헛알람. 0.97%에서 하락 [측정]', 1),
    num('1,011개', '자동 시험, 실패 0 · 서비스 8개를 더한 값 [측정 합계]', 1),
  ], 'n4') +
  `<div class="cols" style="margin-top:14px">` +
  pan('더 잰 것', [
    '원인 구간 맞히기 15/15 · 주기 판정 헛알람 0/872',
    '화면 조회 p95 1,828 → <b>6밀리초</b> · 조회문 예시 실패 65/87 → <b>0/174</b>',
    '첫 글자까지 11.6초 → 0.45~1.18초 · 쓰기 거절 5밀리초',
    '끊긴 동안 모아 둔 1,978건 = 복구 뒤 재전송 1,978건',
    '조회문 예시 검사기 58/58 · 읽기 전용 계정으로 실행 58/58, 오류 0',
  ], { step: 2 }) +
  pan('남은 일', [
    '1주차 P5~P8. 시험 시나리오 39개 중 12개만 실행 가능',
    '2주차 P4~P8 미착수 (18개 중 7건 완료)',
    '서비스를 클러스터에 올리는 일 ' + tbd() + '. 현재 저장소만 클러스터, 서비스는 이 맥의 프로세스',
    'Azure 실측. 리소스 생성 0건 · 배포 0회',
    '첫 글자 정식 p95 · 조회 정확도 반복 측정 ' + tbd('아직 재지 않음'),
  ], { off: true, step: 3 }) + '</div>');

/* ── 11 감사합니다 ────────────────────────────────────── */
// 표지와 같은 템플릿 꼴(사진·띠·로고)을 그대로 재사용한다. 쪽 번호는 넣지 않는다(nopage).
slides.push({
  cover: true, nopage: true, tag: '마무리', title: '감사합니다',
  body: `<div class="cvr end">
  <div class="cvr-photo"></div>
  <div class="cvr-veil"></div><div class="cvr-bandbase"></div><div class="cvr-band"></div>
  <p class="cvr-tx cv-course">2026년 산업맞춤 단기직무능력인증과정<b>AI Native 클라우드 앱 개발 심화과정</b></p>
  <h1 class="cvr-tx cv-title">감사합니다</h1>
  <p class="cvr-tx cv-sub cv-url"><i>데모</i>https://github.com/JJang-404/jang_retail-chatbot.git</p>
  </div>`,
});

// 3) HTML 조립
const css = fs.readFileSync(path.join(here, '_src/deck.css'), 'utf8') + '\n' +
  fs.readFileSync(path.join(here, '_src/deck-core.css'), 'utf8');
// 표지 사진은 두 장(표지·감사합니다)이 함께 쓰므로 변수에 한 번만 담는다
const cssVars = `\n:root{--cover-photo:url("${b64png('assets/template/cover-photo.jpg')}")}\n`;
const js = fs.readFileSync(path.join(here, '_src/deck.js'), 'utf8').replace("'FMC 발표 — '", "'FMC 발표(핵심) — '");
// 단계 등장은 '순서 자체가 뜻을 갖는' 장에만 남긴다(1-based).
//  7 질문이 흘러가는 길 — 분기 → 되돌림 → 가드레일 순서가 설명의 뼈대
//  8 세 번 고친 이야기 — ①②③을 하나씩 짚으며 말한다
// 나머지 장은 열자마자 전부 보인다. 발표자가 →를 눌러도 다음 장으로만 넘어간다.
const STEPPED = new Set([7, 8]);
const numbered = slides.filter((s) => !s.nopage).length;
const sec = slides.map((s, i) => {
  const body = STEPPED.has(i + 1) ? s.body : s.body.replace(/ data-step="\d+"/g, '');
  const pno = s.nopage ? '' : `<div class="pno" aria-hidden="true">${i + 1} / ${numbered}</div>`;
  if (s.cover) return `<section class="slide cover-slide" data-title="${s.title.replace(/"/g, '&quot;')}" data-sec="${s.tag}">${body}${pno}</section>`;
  return `<section class="slide" data-title="${s.title.replace(/"/g, '&quot;')}" data-sec="${s.tag}"><div class="tag">${s.tag}</div><h1>${s.title}</h1>${s.msg ? `<p class="msg">${s.msg}</p>` : ''}<div class="body${s.dg ? ' dgbody' : ''}">${body}</div>${pno}</section>`;
}).join('\n');

const html = `<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>FMC 발표(핵심)</title><style>${css}${cssVars}</style></head><body>
<div id="stage">${sec}</div>
<nav id="bar" aria-label="슬라이드 이동"><button id="prev" type="button">‹ 이전</button><span id="counter" aria-live="polite">1 / ${slides.length}</span><button id="next" type="button">다음 ›</button><span class="sp"></span><button id="ovb" type="button">목록 (Esc)</button><button id="hb" type="button">? 단축키</button></nav>
<div id="ov" hidden><h2>전체 슬라이드 — 클릭하면 이동 · Esc 닫기</h2><div id="grid"></div></div>
<div id="help" hidden><div class="hp"><h2>단축키</h2><table>
<tr><td>→ · Space · PageDown</td><td>다음 (항목이 있으면 한 단계씩)</td></tr>
<tr><td>←  · PageUp</td><td>이전</td></tr>
<tr><td>Home · End</td><td>처음 · 끝</td></tr>
<tr><td>Esc</td><td>전체 슬라이드 목록</td></tr>
<tr><td>?</td><td>이 안내</td></tr></table><p>움직임 줄이기 설정이면 전환·애니메이션 없이 모든 항목이 한 번에 표시</p></div></div>
<script>${js}</script></body></html>`;
const out = path.join(here, 'FMC_발표_핵심.html');
fs.writeFileSync(out, html);
console.log('slides', slides.length, 'bytes', fs.statSync(out).size);
