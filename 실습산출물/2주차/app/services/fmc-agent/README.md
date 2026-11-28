| 항목 | 내용 |
|---|---|
| 문서 ID | W1-P4-04_fmc-agent_README |
| 주차·단계 | 1주차 · P4 개발 |
| 작성일 | 2026-11-27 |
| 입력(근거) | [W1-P3-04 에이전트그래프설계서](../../../P3_설계/W1-P3-04_에이전트그래프설계서.md)(정본 링크 포함), [agent.yaml](../../../P3_설계/api/agent.yaml)·[fmc-data.yaml](../../../P3_설계/api/fmc-data.yaml)·[retrieval.yaml](../../../P3_설계/api/retrieval.yaml), [schema_catalog.json](../../platform/data/postgres/schema_catalog.json), ADR-203·ADR-204 |
| 상태 | 검증 |

# fmc-agent

FMC 멀티에이전트(LangGraph 1.x). chat-service가 `POST /v1/agent/stream`(별칭 `/agent/stream`)으로 부르면 F1 수집 진단·F2 데이터 조회(NL2SQL)·F3 프로토콜 설명으로 라우팅하고, critic 검수를 거친 답을 SSE 5종(agent·citation·token·done·error)으로 보낸다. 출처: 리테일 `실습산출물/1주차/app/services/agent-orchestrator`를 복사해 교체(J-6). 검증 기록: [`P4_개발/W1-P4-04_검증.md`](../../../P4_개발/W1-P4-04_검증.md).

| 항목 | 값 |
|---|---|
| 포트 | 8000 |
| 스택·버전 | [`app/VERSIONS.md` fmc-agent 절](../../VERSIONS.md) — `pyproject.toml` `==` + `uv.lock`(R-1) |
| 그래프·상태·노드 | 설계서 §1~§4 그대로(router·diag_agent·nl2sql_agent·faq_agent·critic·clarify·responder) |

## 파일

```text
app/api.py                 FastAPI: SSE·healthz·400, ToolFailure → error 이벤트
app/graph.py · state.py    StateGraph 조립 · 상태(설계 §2)
app/agents/router.py       F1·F2·F3 점수 + 단서어 가드, 0.6/0.15 → clarify, 쓰기 요청 → F2
app/agents/diag.py         get_path_status(≥1회)·list_alerts → 기준 사실 → LLM 문장(실패 시 코드 진단 문장)
app/agents/nl2sql/         catalog → generate → checker(validate_sql) → executor(fmc_ro) → agent(설명+결과+SQL)
app/agents/faq.py          search_hybrid → 근거 게이트(LLM 전) → 인용 답변
app/agents/critic.py       check_f1·check_f2·check_f3, 되돌림 최대 2회
app/tools/                 toolbox(HTTP 3종) · http(오류 형식·ToolFailure) · untrusted(<tool_data>)
scripts/eval_nl2sql.py     30문항 EX 측정(실DB·실모델)
```

## 안전장치(코드)

| 무엇 | 어디 |
|---|---|
| 쓰기 요청어 → LLM·DB 0회 거절 | `nl2sql/agent.py` `WRITE_INTENT` |
| SELECT 1문장·허용 스키마 4개·위험 노드/함수·LIMIT ≤ 1,000(없으면 붙임) | `nl2sql/checker.py` (sqlglot 30.31.0) |
| 계정 fmc_ro 고정·실행 직전 재검사·READ ONLY·statement_timeout 5초·current_user 확인·1,000행 상한·항상 ROLLBACK | `nl2sql/executor.py` |
| 근거 게이트: 번호 질문은 `msg_in_top5`, 번호 없는 질문은 최고 점수 < 0.6 → LLM 0회 | `faq.py` `gate` (정본 FMC-F005-AC2 2026-11-27 변경) |
| 도구 결과·청크·DB 행 = 데이터(`<tool_data>`), LLM에 도구 미연결 | `tools/untrusted.py`, `agents/common.py` `call_llm` |

## 환경 변수

목록·기본값은 [`app/config.py`](app/config.py) 머리말 표(정본 한 곳). 비밀은 `LITELLM_MASTER_KEY`·`FMC_RO_PASSWORD` 둘이며 Secret → env로만 넣는다(R-3).

## 실행

```bash
cd jang_retail-chatbot/실습산출물/1주차/app/services/fmc-agent
uv run pytest                                   # 가짜 LLM·가짜 도구·가짜 실행기, 소켓 차단
uv run pytest -s app/tests/test_nl2sql.py::test_block_10_of_10_db_calls_zero   # 차단 표 출력

# 로컬 실행(도구 주소는 port-forward 값으로)
export FMC_DATA_URL=http://127.0.0.1:8082 RETRIEVAL_URL=http://127.0.0.1:8001 \
       LLM_BASE_URL=http://localhost:11434/v1 MODEL_ROUTER=exaone3.5:7.8b MODEL_WORKER=exaone3.5:7.8b \
       NL2SQL_PG_HOST=127.0.0.1 NL2SQL_PG_PORT=5432 NL2SQL_PG_DB=fmc   # FMC_RO_PASSWORD 는 Secret 에서 env 로
uv run uvicorn app.api:app --host 127.0.0.1 --port 8000
curl -N -X POST http://127.0.0.1:8000/v1/agent/stream -H 'Content-Type: application/json' \
  -d '{"conversation_id":"6f1c2c1e-1111-4222-8333-444455556666","message":"EQP-03 데이터가 안 들어와요","mode":"operator"}'

docker build -t fmc/fmc-agent:0.0.1 .
```
