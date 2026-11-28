"""매일 언론·논문 수집 — 최소판 (W2-P2-02 요청 3, W2-P1-02 §5 범위).

원문은 저장하지 않는다. 링크·제목·발행일·열람일·이용 조건·짧은 요약(API/RSS 가 주는 것 그대로, 재가공 없음)만 남긴다.
등급 = 공유 등급(기본 `팀내`) × 출처 신뢰도(소스 유형으로 기본 부여, A/B/C). `발표` 승격은 이 스크립트가 하지 않는다(사람 승인 — W2-P1-02 §5).

소스 선정 근거(R-4 — 확인 결과, 2026-11-28)
  학술 서지(Must) : Crossref REST API(api.crossref.org/works) — robots.txt 없음(제한 자체가 없음), 공식 문서가
                    프로그램 접근을 위해 만든 API(User-Agent 에 연락처를 넣는 "polite pool" 권장). 신뢰도 A.
  업계 언론 RSS 1(Should) : semiconductor-today.com/rss/news.xml(실제 피드 — rss.shtml 은 안내 페이지일 뿐 피드가
                    아니다, 2026-11-28 확인) — robots.txt `Disallow:` 없음(전체 허용). 신뢰도 B.
  업계 언론 RSS 2(Should) : semiengineering.com/feed — robots.txt 가 GPTBot·MJ12bot 만 막고 일반 User-agent 는
                    허용. 신뢰도 B.
  **확인하고 뺀 후보**: arXiv(export.arxiv.org, arxiv.org) — robots.txt 가 `export.arxiv.org`는 전체(`/`),
                    `arxiv.org`는 `/api` 경로를 명시적으로 Disallow 한다(일반 `User-agent: *` 블록).
                    공식 API 문서는 프로그램 접근을 위한 것이라 적지만, robots.txt 는 크롤러에 그 경로를 막는다.
                    이 프로젝트는 로봇 배제 표준을 우선해 **Must 소스에서 뺀다**(팀·교수님 확인 필요 항목으로 남김).

실행
  python3.12 -I app/data/tools/collect_news.py --out app/data/raw/news
(네트워크 호출 — 연결 안 되면 그 소스만 '실패'로 기록하고 계속한다. 하루 수집량 상한 50건, 소스당 상한으로 나눔)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

UA = "fmc-2week-research-collector/0.1 (educational project; contact: see repo)"
DAILY_CAP = 50
# 등급표(W2-P1-02 §5): 출처 신뢰도는 소스 유형으로 기본 부여, 공유 등급은 기본 '팀내'
SOURCES = {
    "crossref": {"trust": "A", "cap": 20},
    "semiconductor-today": {"trust": "B", "cap": 15},
    "semiengineering": {"trust": "B", "cap": 15},
}


def http_get(url: str, timeout: int = 15) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 — 공개 API·RSS, GET만
        return r.read()


def fetch_crossref(cap: int) -> list[dict]:
    # sort=published 로 하면 관련성 없이 최근 것부터 와서(무작위 최신 논문 섞임, 2026-11-28 실측으로 확인한 문제),
    # 기본 정렬(관련성)을 쓰고 from-pub-date 필터로만 "매일" 범위를 최근으로 좁힌다.
    q = urlencode({
        "query": "semiconductor fault detection classification FDC SECS",
        "filter": "from-pub-date:2023-01-01",
        "rows": cap,
        "select": "title,DOI,URL,published,container-title,license",
    })
    data = json.loads(http_get(f"https://api.crossref.org/works?{q}"))
    out = []
    for it in data.get("message", {}).get("items", []):
        title = (it.get("title") or [""])[0]
        if not title:
            continue
        pub = it.get("published", {}).get("date-parts", [[None]])[0]
        pub_date = "-".join(str(p) for p in pub if p is not None) if pub and pub[0] else None
        lic = (it.get("license") or [{}])[0].get("URL")
        out.append({
            "source": "crossref", "title": title, "url": it.get("URL"), "doi": it.get("DOI"),
            "container": (it.get("container-title") or [None])[0], "published": pub_date,
            "license_url": lic, "summary": None,  # Crossref 는 초록을 기본 반환하지 않음 — 재가공 요약 금지, None
        })
    return out


def fetch_rss(name: str, url: str, cap: int) -> list[dict]:
    root = ET.fromstring(http_get(url))
    items = root.findall(".//item")[:cap]
    out = []
    for it in items:
        def t(tag: str) -> str | None:
            e = it.find(tag)
            return e.text.strip() if e is not None and e.text else None

        out.append({
            "source": name, "title": t("title"), "url": t("link"), "published": t("pubDate"),
            "summary": (t("description") or "")[:300] or None,  # 요약만, 전문 저장 안 함
        })
    return out


def grade(trust: str) -> dict:
    return {"source_trust": trust, "share_grade": "팀내", "promote_to_presentation": False}  # 승격은 사람 승인(W2-P1-02 §5)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--as-of", default=datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)

    fetchers = {
        "crossref": lambda cap: fetch_crossref(cap),
        "semiconductor-today": lambda cap: fetch_rss("semiconductor-today", "https://semiconductor-today.com/rss/news.xml", cap),
        "semiengineering": lambda cap: fetch_rss("semiengineering", "https://semiengineering.com/feed/", cap),
    }
    records, errors = [], {}
    for name, meta in SOURCES.items():
        try:
            items = fetchers[name](meta["cap"])
        except (urllib.error.URLError, urllib.error.HTTPError, ET.ParseError, TimeoutError) as e:
            errors[name] = f"{type(e).__name__}: {e}"
            continue
        for it in items:
            rec = {
                **it,
                "accessed_on": a.as_of,
                "is_simulated": False,
                "redistribution": "요약·링크만",  # 원문 재배포 안 함(W2-P1-02 §5)
                **grade(meta["trust"]),
                "collect_id": hashlib.sha256(f"{name}:{it.get('url')}".encode()).hexdigest()[:16],
            }
            records.append(rec)
    records = records[:DAILY_CAP]

    out_path = a.out / f"news_{a.as_of}.jsonl"
    with open(out_path, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    report = {
        "as_of": a.as_of, "daily_cap": DAILY_CAP, "건수": len(records),
        "소스별": {s: sum(r["source"] == s for r in records) for s in SOURCES},
        "실패 소스": errors,
        "제외(robots 미허용)": ["arxiv.org(/api Disallow)", "export.arxiv.org(전체 Disallow)"],
    }
    (a.out / "collect_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
