"""W1-P3-01(FMC판) 검사기 — 아키텍처설계서·OpenAPI·FR→서비스 매핑·상대 링크.

출처: 리테일 `실습산출물/1주차/app/tools/check_architecture.py`의 역할(설계서 정합 검사)을 FMC 문서 구조에 맞춰 새로 씀.
실행(1주차 산출물 루트에서): uv run --no-project --python 3.12 --with pyyaml app/tools/check_architecture.py
종료 코드 0 = 모든 항목 PASS.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]  # jang_retail-chatbot/실습산출물/1주차
REPO = ROOT.parents[2]
ARCH = ROOT / "P3_설계/W1-P3-01_아키텍처설계서.md"
VIEW = ROOT / "P2_분석/W1-P2-01_요구사항정본.md"
ADR_DIR = ROOT / "P3_설계/adr"
API_DIR = ROOT / "P3_설계/api"
CANON_ARCH = REPO / "산출물/sdd/01_planning/03_architecture/fmc_architecture.md"
CANON_SPEC = REPO / "산출물/sdd/01_planning/01_feature/fmc_feature_spec.md"
TRACE = REPO / "산출물/sdd/04_verify/fmc_traceability_matrix.md"
SERVICES = ["fmc-web", "api-gateway", "chat-service", "fmc-agent", "fmc-data",
            "retrieval-service", "fmc-tracer", "fmc-simulator"]
# 이전 판 인벤토리 11행의 경로 — 바뀌면 안 된다(W1-P3-02·03이 사용)
STABLE_PATHS = {
    "chat.yaml": ["/api/chat/stream", "/api/chat/conversations"],
    "agent.yaml": ["/v1/agent/stream", "/healthz"],
    "fmc-data.yaml": ["/api/fmc/equipment/{equipmentId}/path", "/api/fmc/equipment",
                      "/api/fmc/alerts", "/api/fmc/equipment/{equipmentId}/judgement", "/healthz"],
    "retrieval.yaml": ["/v1/search/hybrid", "/v1/ingest/seed", "/healthz"],
}
EVENTS = {"agent", "citation", "token", "done", "error"}

results: list[tuple[str, str, bool, str]] = []


def check(name: str, rule: str, ok: bool, evidence: str) -> None:
    results.append((name, rule, ok, evidence))


def section(md: str, title_prefix: str) -> str:
    m = re.search(rf"^(#+) {re.escape(title_prefix)}.*?$", md, re.M)
    if not m:
        return ""
    level = len(m.group(1))
    rest = md[m.end():]
    end = re.search(rf"^#{{1,{level}}} ", rest, re.M)
    return rest[: end.start()] if end else rest


def rows(md: str) -> list[list[str]]:
    out = []
    for ln in md.splitlines():
        if ln.startswith("|") and not re.match(r"^\|\s*-", ln):
            out.append([c.strip() for c in ln.strip().strip("|").split("|")])
    return out


def slug(h: str) -> str:
    h = re.sub(r"[`*]", "", h.strip().lower())
    return re.sub(r"[^\w\- ]", "", h).replace(" ", "-")


def anchors(md: str) -> set[str]:
    return {slug(m.group(1)) for m in re.finditer(r"^#+ (.+)$", md, re.M)}


def links(path: Path) -> list[tuple[str, str]]:
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    return [(m.group(1), path.name) for m in re.finditer(r"\]\(([^)\s]+)\)", text)]


def main() -> int:
    arch = ARCH.read_text(encoding="utf-8")

    # 1) FC-01~14가 설계서 §1.1 표에 모두 있음
    canon_fc = sorted(set(re.findall(r"^\| (FC-\d\d) \|", CANON_ARCH.read_text(encoding="utf-8"), re.M)))
    t11 = {r[0] for r in rows(section(arch, "1.1 ")) if r and r[0].startswith("FC-")}
    missing = [f for f in canon_fc if f not in t11]
    check("FC-01~14가 설계 표(§1.1)에 있음", f"정본 {len(canon_fc)}개 중 누락 0", len(canon_fc) == 14 and not missing,
          f"정본 {len(canon_fc)} · 표 {len(t11)} · 누락 {missing}")

    # 2) 서비스 8개 표(§1): 8행, 포트·네임스페이스 칸 비어 있지 않음
    t1 = [r for r in rows(section(arch, "1. 서비스 8개")) if r and r[0] in SERVICES]
    names = [r[0] for r in t1]
    blanks = [r[0] for r in t1 if not r[7] or not r[8]]
    check("서비스 8개 표(책임·데이터·통신·포트)", "8행, 포트·네임스페이스 공란 0",
          sorted(names) == sorted(SERVICES) and not blanks, f"행 {len(names)} · 공란 {blanks}")

    # 3) 모든 FR이 서비스 1개 이상에 매핑 + 매트릭스 FC 포함
    spec = CANON_SPEC.read_text(encoding="utf-8")
    frs = sorted(set(f"FMC-{f}" for f in re.findall(r"^### (F\d{3}) ", spec, re.M)))
    view_rows = {r[0]: r for r in rows(section(VIEW.read_text(encoding="utf-8"), "2. 요구 색인")) if r and r[0].startswith("FMC-F")}
    trace_fc: dict[str, set[str]] = {}
    for r in rows(TRACE.read_text(encoding="utf-8")):
        if r and r[0].startswith("FMC-F") and len(r) >= 10:
            trace_fc.setdefault(r[0][:8], set()).update(re.findall(r"FC-\d\d", r[1]))
    unmapped, lacking = [], {}
    known = SERVICES + ["ai-gateway", "PostgreSQL", "배포 파이프라인"]
    for f in frs:
        cell = view_rows.get(f, [""] * 7)[6] if len(view_rows.get(f, [])) >= 7 else ""
        if not any(s in cell for s in known):
            unmapped.append(f)
        miss = trace_fc.get(f, set()) - set(re.findall(r"FC-\d\d", cell))
        if miss:
            lacking[f] = sorted(miss)
    check("모든 FR → 서비스 ≥ 1 (W1-P2-01 §2)", f"FR {len(frs)}개 미매핑 0", len(frs) >= 9 and not unmapped,
          f"FR {len(frs)} · 미매핑 {unmapped}")
    check("FR 서비스 열 ⊇ 추적성 매트릭스 FC", "누락 0", not lacking, f"누락 {lacking}")

    # 4) OpenAPI: 4개 파싱, 안정 경로 존재, 이벤트 5종 일치(agent·chat)
    specs = {}
    for name in ["chat.yaml", "fmc-data.yaml", "retrieval.yaml", "agent.yaml"]:
        specs[name] = yaml.safe_load((API_DIR / name).read_text(encoding="utf-8"))
    lost = {n: [p for p in ps if p not in specs[n]["paths"]] for n, ps in STABLE_PATHS.items()}
    lost = {k: v for k, v in lost.items() if v}
    check("OpenAPI 4개 · 인벤토리 경로 유지", "파일 4 · 빠진 경로 0", len(specs) == 4 and not lost,
          f"파일 {len(specs)} · 빠진 경로 {lost}")
    ev = {}
    for n in ["agent.yaml", "chat.yaml"]:
        se = specs[n]["components"]["schemas"]["StreamEvent"]
        ev[n] = set(se["discriminator"]["mapping"])
    def core(o):  # 설명·예시는 파일마다 다를 수 있다 — 구조(타입·필수·enum)만 비교
        if isinstance(o, dict):
            return {k: core(v) for k, v in o.items() if k not in ("description", "examples")}
        return [core(v) for v in o] if isinstance(o, list) else o

    same = all(
        core(specs["agent.yaml"]["components"]["schemas"][s]) == core(specs["chat.yaml"]["components"]["schemas"][s])
        for s in ["AgentEvent", "CitationEvent", "TokenEvent", "ErrorEvent", "Refusal"])
    check("스트림 이벤트 5종(FMC-F006-AC1)", "agent·chat 모두 5종, 정의 일치",
          ev["agent.yaml"] == EVENTS and ev["chat.yaml"] == EVENTS and same,
          f"agent {sorted(ev['agent.yaml'])} · chat 같음={ev['chat.yaml'] == EVENTS} · 정의 일치={same}")
    modes = specs["chat.yaml"]["components"]["schemas"]["ChatRequest"]["properties"]["mode"]["enum"]
    check("mode = operator 하나(ADR-202)", "enum [operator]", modes == ["operator"], f"{modes}")

    # 5) 게이트웨이 라우팅·AI 게이트웨이 항목
    route = section(arch, "2.1 ")
    check("api-gateway 라우트(/api/chat/** · /api/fmc/**)", "두 접두사와 타임아웃 기재",
          "/api/chat/**" in route and "/api/fmc/**" in route and "/api/chat/stream" in route and "초" in route,
          "§2.1 표")
    ai = section(arch, "3. AI Gateway")
    check("AI 게이트웨이 별칭·폴백·타임아웃·사용량", "별칭 3 · 폴백 chat-large→chat-small · 사용량",
          all(a in ai for a in ["chat-small", "chat-large", "embed"]) and '"chat-large": ["chat-small"]' in ai
          and "사용량" in ai and "타임아웃" in ai, "§3")
    seq = section(arch, "4. 시퀀스")
    fsd = [f for f in ["FSD-01", "FSD-02", "FSD-03"] if f in seq]
    seqf00 = section(arch, "4.2 ")
    both = "api-gateway" in seqf00 and "ai-gateway" in seqf00
    check("시퀀스 FSD-01~03 점검 + 게이트웨이 2종", "3개 점검, 보충 SEQ-F00에 둘 다",
          len(fsd) == 3 and both, f"점검 {fsd} · SEQ-F00 두 게이트웨이={both}")

    # 6) Mermaid 펜스 짝
    fences = arch.count("```")
    check("코드 펜스 짝", "짝수", fences % 2 == 0, f"``` {fences}개, mermaid {arch.count('```mermaid')}개")

    # 7) 상대 링크(파일 + 앵커)
    files = [ARCH, VIEW, ROOT / "P3_설계/W1-P3-01_검증.md"] + sorted(ADR_DIR.glob("*.md"))
    broken, total = [], 0
    for f in files:
        if not f.exists():
            broken.append(f"(없음) {f.name}")
            continue
        for href, src in links(f):
            if re.match(r"^[a-z]+:", href):
                continue
            total += 1
            target, _, frag = href.partition("#")
            tp = (f.parent / target).resolve() if target else f
            if not tp.exists():
                broken.append(f"{src}: {href}")
                continue
            if frag and tp.suffix == ".md" and frag not in anchors(tp.read_text(encoding="utf-8")):
                broken.append(f"{src}: {href} (앵커)")
    check("상대 링크(파일·앵커)", "깨짐 0", not broken, f"링크 {total} · 깨짐 {broken}")

    # 8) 정본 문장 복사 금지(J-5): 설계서 줄 중 정본 아키텍처·시퀀스와 60자 넘게 같은 줄
    canon_lines = set()
    for p in [CANON_ARCH, REPO / "산출물/sdd/01_planning/03_architecture/fmc_sequence_diagrams.md"]:
        canon_lines |= {ln.strip() for ln in p.read_text(encoding="utf-8").splitlines() if len(ln.strip()) > 60}
    copied = [ln[:40] for ln in arch.splitlines() if ln.strip() in canon_lines]
    check("정본 60자 초과 줄 복사 없음(J-5)", "0건", not copied, f"{copied}")

    print("| 검증 항목 | 기준 | 결과 | 증적 |")
    print("|---|---|---|---|")
    for n, r, ok, e in results:
        print(f"| {n} | {r} | {'PASS' if ok else 'FAIL'} | {e} |")
    allok = all(x[2] for x in results)
    print(f"\n종합: {'PASS' if allok else 'FAIL'} ({sum(1 for x in results if x[2])}/{len(results)})")
    return 0 if allok else 1


if __name__ == "__main__":
    sys.exit(main())
