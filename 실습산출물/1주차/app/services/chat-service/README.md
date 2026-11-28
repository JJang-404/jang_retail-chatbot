| 항목 | 내용 |
|---|---|
| 문서 ID | W1-P4-02 chat-service README (FMC) |
| 주차·단계 | 1주차 · P4 개발 |
| 작성일 | 2026-11-27 |
| 입력(근거) | 계약 [`chat.yaml`](../../../P3_설계/api/chat.yaml)·[`agent.yaml`](../../../P3_설계/api/agent.yaml), DDL [`V1__init.sql`](../../platform/data/postgres/V1__init.sql) chat 구간, [W1-P3-01 아키텍처설계서](../../../P3_설계/W1-P3-01_아키텍처설계서.md) §1·§3.3·§4.2, 복사 원본 리테일 [`chat-service`](../../../../../../실습산출물/1주차/app/services/chat-service/) |
| 상태 | 검증 |

# chat-service (FMC, FC-03)

채팅 스트림 중계와 대화 이력 저장을 맡는 Spring Boot 서비스. 포트 **8081**, PostgreSQL `chat` 스키마 소유.
리테일 1주차 chat-service를 복사해 고쳤다(J-6). 패키지 `com.retail.chat` → `com.fmc.chat`, 빌드 버전은 리테일 그대로.

## 리테일에서 바꾼 것

| 항목 | 리테일 | FMC |
|---|---|---|
| 상류 | agent-orchestrator | fmc-agent `POST /v1/agent/stream`(경로는 `AGENT_STREAM_PATH`로 바꿀 수 있음) |
| `mode` | customer·marketer | `operator` 하나(ADR-202). 다른 값은 400, DB CHECK도 operator만 |
| 문구 옵션 | `options`(CopyOptions) 전달 | 삭제 |
| done 추가 필드 | route·needs_review·latency_ms | + refusal·sql·clarify.options·simulated — **손대지 않고 그대로 중계**, `sql`은 `chat.message.executed_sql`(V2)에 저장하고 메시지 조회 `sql`로 돌려준다 |
| 타임아웃 | 이벤트 사이 무응답 60초 | + 한 턴 전체 170초(fmc-agent 150초 < 170초 < 게이트웨이 180초, W1-P3-01 §3.3) |
| PII 마스킹 | 전화·이메일 | + 주민등록번호. 대표번호는 `-` 구분만(센서 값 `1500.1234` 오탐 방지) |
| 마이그레이션 | V1(리테일) | V1 = 플랫폼 DDL chat 구간 글자 그대로 + V2 `executed_sql`. `baseline-on-migrate`(기준선 0)로 플랫폼 DDL이 먼저 깔린 DB에서도 기동 |
| 프로브 | `/actuator/health/{liveness,readiness}` | + `/healthz`(readiness와 같은 판정, OpenAPI 숨김) |
| 제목 요약 프롬프트 | 쇼핑 상담 | 설비 데이터 수집 점검(FMC) |

## 엔드포인트 (계약 chat.yaml)

| 메서드 | 경로 | 성공 | 오류 |
|---|---|---|---|
| POST | `/api/chat/stream` | 200 `text/event-stream`(agent·citation·token·done·error, 15초 keep-alive) | 400(스트림 전), 시작 후 오류는 `error` 이벤트 |
| POST | `/api/chat/conversations` | 201 | 400 |
| GET | `/api/chat/conversations?rating=up\|down\|none&page&size` | 200 | 400 |
| GET | `/api/chat/conversations/{conversationId}/messages` | 200 | 404 |
| PUT | `/api/chat/messages/{messageId}/feedback` | 200 | 400·404 |
| GET | `/api/chat/feedback?rating=up\|down&page&size` | 200 | 400 |
| GET | `/healthz`, `/actuator/health/readiness`, `/actuator/health/liveness` | 200 | 503 |
| GET | `/v3/api-docs`, `/swagger-ui/index.html` | 200 | — |

## 환경 변수

| 변수 | 기본값 | 설명 |
|---|---|---|
| `SERVER_PORT` | `8081` | 서비스 포트 |
| `DB_URL` | `jdbc:postgresql://postgresql.fmc-store.svc.cluster.local:5432/fmc` | JDBC URL(서비스·DB 이름은 확인 필요 — k8s 매니페스트에서 확정) |
| `DB_USER` | `postgres` | DB 사용자 |
| `POSTGRES_PASSWORD` | (없음) | DB 비밀번호 — K8s Secret(R-3) |
| `AGENT_URL` | `http://fmc-agent.fmc-app.svc.cluster.local:8000` | fmc-agent 주소 |
| `AGENT_STREAM_PATH` | `/v1/agent/stream` | fmc-agent 스트림 경로(agent.yaml) |
| `AGENT_IDLE_TIMEOUT` | `60s` | 이벤트 사이 무응답 한도 → `UPSTREAM_TIMEOUT` |
| `AGENT_TURN_TIMEOUT` | `170s` | 한 턴 전체 한도 → `UPSTREAM_TIMEOUT` |
| `AGENT_CONNECT_TIMEOUT` | `2s` | 연결 타임아웃 |
| `STREAM_KEEP_ALIVE` | `15s` | `: keep-alive` 주석 줄 간격 |
| `AI_GATEWAY_URL` | `http://ai-gateway.ai.svc.cluster.local:4000` | LiteLLM(리테일과 공유, ADR-004) |
| `LITELLM_MASTER_KEY` | `not-set`(자리표시) | LiteLLM 키 — K8s Secret |
| `TITLE_MODEL` | `chat-small` | 제목 요약 모델 별칭 |
| `TITLE_ENABLED` | `true` | 제목 요약 사용 여부 |
| `LOG_FORMAT` | `logstash` | 구조화 JSON 로그(MDC `requestId` 필드) |

## 실행·테스트

```bash
cd jang_retail-chatbot/실습산출물/1주차/app/services/chat-service
./gradlew test bootJar          # Docker 필요(Testcontainers postgres:18.7, 로컬 이미지)
docker build -t fmc/chat-service:0.1.0 .   # 이미지(이번 단계에서는 실행 안 함)

curl -N -H 'Content-Type: application/json' -H 'X-Request-Id: demo-1' \
  -d '{"message":"EQP-03 데이터가 안 들어와요","mode":"operator"}' http://localhost:8081/api/chat/stream
```

테스트 구성·결과는 [W1-P4-02_검증_chat-service.md](../../../P4_개발/W1-P4-02_검증_chat-service.md). 가짜 fmc-agent는 `src/test/.../support/StubOrchestrator`(Reactor Netty), 제목 요약기는 `@MockitoBean`.
