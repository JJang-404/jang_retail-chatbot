| 항목 | 내용 |
|---|---|
| 문서 ID | W1-P4-02 검증 — B) chat-service (메인 세션이 `W1-P4-02_검증.md`로 합침) |
| 주차·단계 | 1주차 · P4 개발 |
| 작성일 | 2026-11-27 |
| 입력(근거) | 프롬프트 `실습자료/FMC_1주차_실습_프롬프트.md` §W1-P4-02 요청 2·4·5, 계약 [`chat.yaml`](../P3_설계/api/chat.yaml)·[`agent.yaml`](../P3_설계/api/agent.yaml), DDL [`V1__init.sql`](../app/platform/data/postgres/V1__init.sql), [W1-P3-01](../P3_설계/W1-P3-01_아키텍처설계서.md) §1·§3.3 |
| 상태 | 검증 |

## 과제 요구 → 위치

| 요청 | 위치 |
|---|---|
| 2 `POST /api/chat/stream`(SSE, fmc-agent 중계) | [`ChatStreamService`](../app/services/chat-service/src/main/java/com/fmc/chat/service/ChatStreamService.java)·[`AgentClient`](../app/services/chat-service/src/main/java/com/fmc/chat/service/AgentClient.java) |
| 2 대화·메시지 저장(`chat`), Flyway | [`ChatStore`](../app/services/chat-service/src/main/java/com/fmc/chat/service/ChatStore.java), [`db/migration/V1·V2`](../app/services/chat-service/src/main/resources/db/migration/) |
| 2 피드백 👍/👎, 대화 목록 | [`ConversationController`](../app/services/chat-service/src/main/java/com/fmc/chat/web/ConversationController.java)·`ConversationService` |
| 2 PII 마스킹, `mode=operator` | [`PiiMasker`](../app/services/chat-service/src/main/java/com/fmc/chat/support/PiiMasker.java), [`Dtos`](../app/services/chat-service/src/main/java/com/fmc/chat/web/dto/Dtos.java) |
| 2 단위 테스트 | [`src/test`](../app/services/chat-service/src/test/java/com/fmc/chat/) |
| 4 JSON 로그(requestId)·`/healthz`·readiness·환경 변수 | `application.yaml`, [`RequestIdFilter`](../app/services/chat-service/src/main/java/com/fmc/chat/web/RequestIdFilter.java), [`HealthzController`](../app/services/chat-service/src/main/java/com/fmc/chat/web/HealthzController.java), [README 환경 변수](../app/services/chat-service/README.md#환경-변수) |
| 5 계약 대조 | 아래 §3 |

복사 원본: 리테일 `실습산출물/1주차/app/services/chat-service`(build/·.gradle/ 제외). 패키지 `com.retail.chat` → `com.fmc.chat`, `group` 외 빌드 버전 변경 없음(R-1, 새 의존성 0 → `app/VERSIONS.md` 변경 없음). 리테일과 바뀐 점 표는 [README](../app/services/chat-service/README.md#리테일에서-바꾼-것).

## 1. 실행 명령

```bash
cd jang_retail-chatbot/실습산출물/1주차/app/services/chat-service
./gradlew --no-daemon clean test bootJar      # JDK 21.0.13, Gradle 9.8.2(wrapper), Docker 29.9.3, postgres:18.7 로컬 이미지

# 실기동 점검(임시 postgres:18.7 컨테이너, 비밀번호는 임시 env 파일 — 끝난 뒤 컨테이너·파일 삭제)
docker exec -i <pg> psql -v ON_ERROR_STOP=1 -U postgres -d fmc < ../../platform/data/postgres/V1__init.sql   # 플랫폼 DDL 먼저
DB_URL=jdbc:postgresql://127.0.0.1:25433/fmc AGENT_URL=http://127.0.0.1:9 SERVER_PORT=18081 TITLE_ENABLED=false \
  java -jar build/libs/chat-service-0.1.0.jar
curl /healthz · /actuator/health/readiness · POST /api/chat/stream(operator, customer)
```

## 2. 결과

| 검증 항목 | 기준 | 결과 | 증적 |
|---|---|---|---|
| `./gradlew test bootJar` | 성공 | **PASS** — BUILD SUCCESSFUL, 테스트 71개 실패 0·오류 0·건너뜀 0, `build/libs/chat-service-0.1.0.jar` | `build/test-results/test/*.xml` |
| 테스트 분포 | — | ChatStreamIntegration 16 · ConversationApiIntegration 8 · SchemaValidation 4 · ApiContract 3 · SwaggerUi 3 · SwaggerApi 1 · TitleService 3 · OpenApiSchemaValidator 3 · PiiMasker 30 | 같음 |
| SSE 5종 중계 | agent·citation·token 은 data 바이트 그대로, done 은 원래 필드 + conversation_id·message_id | PASS | `relaysEventsInOrderAndPersistsMessages` |
| done 추가 필드 | refusal·sql·clarify.options·simulated 손대지 않음, 다른 필드 추가 없음 | PASS — 필드 집합 = 원래 + 2개 | `relaysAndPersistsSql`·`relaysRefusalAsNormalDone`·`relaysClarifyOptions` |
| sql 저장 | done.sql → `chat.message.executed_sql` → 메시지 조회 `sql` | PASS(거절이면 NULL) | 같음 |
| 오류 → error 이벤트 | 상류 error 중계, done 없이 끝·끊김·HTTP 503 → UPSTREAM_ERROR, 무응답 1초·한 턴 4초(테스트값) → UPSTREAM_TIMEOUT, request_id 포함 | PASS | `upstream*`·`turnTimeoutWhileUpstreamKeepsTalking` |
| keep-alive | `: keep-alive` 주석 줄 | PASS | `sendsKeepAliveComments` |
| 저장 | user(마스킹)·assistant(citations JSONB·route·ttft·total·request_id) | PASS | 위 정상 테스트 |
| 피드백·대화 목록 | 덮어쓰기 1행, 최근 순, rating up/down/none, size ≤ 50, 404 | PASS | `ConversationApiIntegrationTest` |
| `mode=operator` 만 | customer·marketer·admin → 400(스트림·대화 생성), DB CHECK 위반 | PASS | `retailModesRejected`·`createConversation` |
| PII 마스킹 | 전화·이메일·주민번호 가림, FMC 질문(EQP-03·S6F11·1500.1234·날짜·IP·로트) 그대로 | PASS 30건 | `PiiMaskerTest` |
| Flyway | 빈 DB: V1·V2 적용 + `ddl-auto=validate` / 플랫폼 V1 선적용 DB: 기준선 0 → V1·V2 / 기준선 설정 없으면 실패 | PASS | `SchemaValidationTest` |
| V1 = 플랫폼 DDL chat 구간 | 글자 일치 | PASS | `v1MatchesPlatformChatSection` |
| `/healthz`·readiness | 200 `{"status":"ok"}`, `/actuator/health/readiness` 200 UP | PASS(테스트 + 실기동) | `healthz` 테스트, 실기동 응답 |
| JSON 로그 requestId | 요청 로그 JSON 한 줄에 `"requestId"` | PASS(실기동) — 예: `{"message":"POST /api/chat/stream -> 200 OK (965 ms, onComplete)",…,"requestId":"smoke-req-1"}`, 원문 전화번호 로그 0건 | 실기동 로그 |
| 실기동 스트림 | fmc-agent 없음 → `event:error` `UPSTREAM_ERROR`, request_id = 보낸 값 / mode=customer → 400 | PASS | 실기동 응답 |
| 실기동 Flyway | 플랫폼 V1 선적용 DB에서 `<< Flyway Baseline >>`(0) → V1 → V2 성공, 저장 질문 `EQP-03 데이터가 안 들어와요 [PHONE]` | PASS | `chat.flyway_schema_history` 조회 |

## 3. 계약 대조 (chat.yaml ↔ `/v3/api-docs`)

| 엔드포인트 | 계약 | 구현 | 일치 |
|---|---|---|---|
| `POST /api/chat/stream` | 200(SSE)·400·504 | 200(SSE)·400·504 | O |
| `POST /api/chat/conversations` | 201·400 | 201·400 | O |
| `GET /api/chat/conversations` | 200·400 | 200·400 | O |
| `GET /api/chat/conversations/{conversationId}/messages` | 200·404 | 200·404 | O |
| `PUT /api/chat/messages/{messageId}/feedback` | 200·400·404 | 200·400·404 | O |
| `GET /api/chat/feedback` | 200·400 | 200·400 | O |

스키마 필드·required(ChatRequest·Conversation·ConversationPage·Message·FeedbackRequest·Feedback·Error)와 `mode` enum `[operator]`도 7/7 + 1 일치(`build/contract/schema-diff.md`). SwaggerApiTest: 명세 operation 6개 정상 호출 6/6(커버리지 100%), 잘못된 입력 포함 12/12 통과. **불일치 0 → PASS.**

참고(계약 밖, 불일치로 세지 않음): `/healthz`·`/actuator/**`는 운영 경로라 OpenAPI에서 숨김. 504는 계약대로 문서화했지만 구현은 스트림 시작 후 `error` 이벤트로 알리므로 504를 내는 경로가 없다(리테일과 같음).

## 4. 실패·재시도

| 회차 | 실패 | 원인 | 수정 |
|---|---|---|---|
| 1 | `SwaggerUiTest` 1건(70개 중) | info.title 기대값이 리테일 `chat-service API` | 기대값을 chat.yaml 제목 `chat-service API (FMC)`로 |
| 2 | 없음(70/70) | — | 이후 계약 대조에서 Message 응답에 계약 밖 `needs_review` 발견 → 응답에서 제거, 스키마 필드 대조 테스트 추가 |
| 3 | 없음(71/71) | — | — |

## 5. 설정 키 확인(R-4)

- `spring.flyway.baseline-on-migrate`·`baseline-version`·`default-schema`·`schemas`: `spring-boot-flyway-4.1.2.jar` `META-INF/spring-configuration-metadata.json`에서 확인(2026-11-27).
- `/healthz`의 `ApplicationAvailability`·`ReadinessState`: Spring Boot "Application Availability" API, Boot 4.1.2로 컴파일·테스트 확인.
- Spring AI·springdoc·actuator 키: 리테일 W1-P4-02에서 확인한 키 그대로(새 키 없음).
- 확인 필요(코드 주석): PostgreSQL 서비스·DB 이름 `postgresql.fmc-store…/fmc` — k8s 매니페스트에서 확정. 제목 요약 LiteLLM 호출에 요청마다 X-Request-Id 싣는 방법(리테일과 같음).

## 6. 실행하지 않은 것·남은 일

- 실행 안 함: 실제 fmc-agent·LiteLLM 연동(가짜 상류·모킹으로만), `docker build`, k3d 배포, 게이트웨이 경유 호출.
- 실기동 점검은 Message `needs_review` 제거 전 jar로 했다(바뀐 것은 응답 필드 하나, 테스트 71개는 제거 후 실행).
- **데이터 설계 반영 필요**: V2 `chat.message.executed_sql`(계약 Message.sql 저장용)이 플랫폼 `V1__init.sql`·`W1-P3-02_데이터설계서.md`에는 없다. 메인 세션에서 데이터설계서 갭으로 기록하거나 플랫폼 DDL에 칼럼을 더할지 결정(더하면 `v1MatchesPlatformChatSection` 때문에 서비스 V1도 같이 고칠 것).
- 계약 제안: Message에 `needs_review`(DB에는 있음)를 넣을지 — 넣으면 DTO에 한 줄 되살린다.
