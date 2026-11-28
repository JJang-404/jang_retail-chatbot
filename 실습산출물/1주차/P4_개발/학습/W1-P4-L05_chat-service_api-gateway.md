# W1-P4-L05 chat-service·api-gateway 학습 가이드 — 채팅 질문이 화면까지 가는 길

| 항목 | 내용 |
|---|---|
| 문서 ID | W1-P4-L05 |
| 주차·단계 | 1주차 · P4 개발(학습) |
| 작성일 | 2026-11-28 (갱신: 같은 날 W1-P3-06 Q — 게이트웨이 변경 없음, demo clear 본문만 확장) |
| 입력(근거) | 코드 [`app/services/chat-service/`](../../app/services/chat-service/)(`src/main/java/com/fmc/chat/**`, `application.yaml`, `db/migration/V1__init.sql`·`V2__message_executed_sql.sql`, `src/test/**`, `build.gradle`, `README.md`), [`app/services/api-gateway/`](../../app/services/api-gateway/)(`ApiGatewayApplication.java`·`GatewayErrorHandler.java`·`RequestIdWebFilter.java`, `application.yml`, `src/test/**`, `build.gradle`, `README.md`), [`app/scripts/dev-up.sh`](../../app/scripts/dev-up.sh), 설계 [W1-P3-01 아키텍처설계서](../../P3_설계/W1-P3-01_아키텍처설계서.md) §2·§3.3·§4, [chat.yaml](../../P3_설계/api/chat.yaml), [W1-P3-06 모니터링재설계](../../P3_설계/W1-P3-06_모니터링재설계.md) §3 |
| 상태 | 초안 |

> 요구·결정 정본은 [`산출물/sdd/`](../../../../../산출물/sdd/)에 있다. 기능 정의는 [fmc_feature_spec.md](../../../../../산출물/sdd/01_planning/01_feature/fmc_feature_spec.md), 구성요소(FC-01~FC-14)는 [fmc_architecture.md](../../../../../산출물/sdd/01_planning/03_architecture/fmc_architecture.md)를 본다. 이 문서는 정본을 옮겨 적지 않는다.
>
> 표기: `파일:줄`의 파일 위치는 아래 두 접두사를 줄인 것이다.
> - gateway → `app/services/api-gateway/src/main/java/com/fmc/gateway/`
> - chat → `app/services/chat-service/src/main/java/com/fmc/chat/`
> - 줄 번호는 2026-11-28에 `cat -n`으로 확인한 값이다. 코드가 바뀌면 어긋날 수 있다.

---

## 1. 한 줄 요약 · 왜 있나

- **api-gateway**: 브라우저 요청이 들어오는 단 하나의 입구. 경로를 보고 알맞은 서비스로 넘긴다.
  - 라우팅(routing): 요청 경로·메서드를 보고 어느 서버로 보낼지 정하는 일.
  - 코드에는 요청 ID 필터와 오류 JSON 처리기 두 개만 있다. 길 안내 규칙은 `application.yml`에 있다.
- **chat-service**: 채팅 질문을 받아 fmc-agent에 넘기고, 돌아오는 답변 스트림을 화면으로 중계하면서 대화를 DB에 저장한다.
  - SSE(Server-Sent Events): 서버가 한 HTTP 응답 안에서 이벤트를 여러 번 나눠 보내는 방식. 답변 글자가 생기는 대로 화면에 뜨게 한다.
  - 하는 일: 대화·메시지·피드백 저장, 질문 개인정보 가리기(PII 마스킹), 실행 SQL 저장, 대화 제목 요약.
- 왜 나눴나
  - 게이트웨이: CORS·요청 ID·타임아웃·오류 형식을 한곳에서 맞춘다(설계서 §2.2).
  - chat-service: 화면 쪽 대화 이력은 이 서비스만 가진다(PostgreSQL `chat` 스키마 소유). fmc-agent는 저장하지 않고 답만 만든다.

## 2. 폴더 구조 (중요 파일만)

```
app/services/api-gateway/
├── build.gradle                         Spring Boot 4.1.2, Spring Cloud 2025.1.4, WireMock 3.13.2(테스트)
├── src/main/java/com/fmc/gateway/
│   ├── ApiGatewayApplication.java       시작점(main)
│   ├── RequestIdWebFilter.java          X-Request-Id 정하기·전파, 접근 로그 한 줄
│   └── GatewayErrorHandler.java         게이트웨이가 만든 오류 → {code,message,request_id} JSON
├── src/main/resources/application.yml   라우트 6개·타임아웃·CORS·SSE 무버퍼 설정
└── src/test/java/com/fmc/gateway/       WireMock으로 하위 서비스를 흉내 내는 통합 테스트 10개 파일

app/services/chat-service/
├── build.gradle                         webflux + data-jpa + flyway + Spring AI 2.0.1(openai) + springdoc 3.2.0
├── src/main/java/com/fmc/chat/
│   ├── ChatServiceApplication.java      시작점(main), @ConfigurationPropertiesScan
│   ├── config/ChatProperties.java       chat.* 설정을 담는 record
│   ├── config/OpenApiConfig.java        Swagger 문서 머리 정보
│   ├── web/ChatController.java          POST /api/chat/stream (SSE)
│   ├── web/ConversationController.java  대화·메시지·피드백 REST 5개
│   ├── web/RequestIdFilter.java         X-Request-Id 받기·응답 헤더·접근 로그
│   ├── web/GlobalExceptionHandler.java  예외 → {code,message,request_id}
│   ├── web/HealthzController.java       GET /healthz
│   ├── web/dto/Dtos.java                요청·응답 record 모음(chat.yaml 스키마)
│   ├── service/ChatStreamService.java   스트림 중계의 핵심(타임아웃·keep-alive·done 저장)
│   ├── service/AgentClient.java         fmc-agent SSE 호출(WebClient)
│   ├── service/ChatStore.java           한 턴의 DB 작업(질문 저장·답변 저장·제목 저장)
│   ├── service/ConversationService.java REST 업무 로직(목록·메시지·피드백)
│   ├── service/TitleService.java        제목 요약을 비동기로 시작
│   ├── service/TitleSummarizer.java     제목 요약 인터페이스
│   ├── service/SpringAiTitleSummarizer.java  Spring AI ChatClient로 LiteLLM 호출
│   ├── support/PiiMasker.java           이메일·주민번호·전화번호 가리기
│   ├── support/RequestIds.java          요청 ID 도우미(MDC 로그)
│   ├── support/ApiException.java        상태 코드를 담은 예외
│   └── domain/                          엔티티 3개 + Repository 3개
├── src/main/resources/application.yaml  DB·Flyway·JPA·Spring AI·chat.* 설정
├── src/main/resources/db/migration/     V1__init.sql(chat 테이블 3개), V2__message_executed_sql.sql
└── src/test/java/com/fmc/chat/          Testcontainers PostgreSQL + 가짜 fmc-agent(StubOrchestrator)
```

## 3. 구조도

### 3.1 클래스 관계 (Controller → Service → Repository)

```mermaid
flowchart LR
  WEB["fmc-web 5183"] --> RIDW
  subgraph GW["api-gateway"]
    RIDW["RequestIdWebFilter"] --> ROUTES["application.yml 라우트"]
    ROUTES -. "타임아웃·연결 실패·라우트 없음" .-> GEH["GatewayErrorHandler"]
  end
  ROUTES -->|"/api/chat/**"| RIF
  ROUTES -->|"/api/fmc/**"| DATA["fmc-data 8082"]
  ROUTES -->|"/api/demo/** StripPrefix=1"| LIVE["fmc-live 8090"]
  subgraph CS["chat-service 8081"]
    RIF["RequestIdFilter"] --> CC["ChatController"]
    RIF --> CVC["ConversationController"]
    CC --> CSS["ChatStreamService"]
    CSS --> STORE["ChatStore"]
    CSS --> AC["AgentClient"]
    CSS --> TS["TitleService"]
    TS --> TSI["TitleSummarizer 인터페이스"]
    SATS["SpringAiTitleSummarizer"] -. "구현" .-> TSI
    TS --> STORE
    STORE --> PII["PiiMasker"]
    STORE --> CR["ConversationRepository"]
    STORE --> MR["MessageRepository"]
    CVC --> CVS["ConversationService"]
    CVS --> CR
    CVS --> MR
    CVS --> FR["FeedbackRepository"]
    GEX["GlobalExceptionHandler"]
  end
  AC -->|"POST /v1/agent/stream"| AGENT["fmc-agent 8000"]
  SATS -->|"chat-small"| LLM["LiteLLM ai-gateway"]
  CR --> PG[("PostgreSQL chat 스키마")]
  MR --> PG
  FR --> PG
```

- `GlobalExceptionHandler`는 어느 컨트롤러에서 던진 예외든 받아 JSON으로 바꾼다(선이 없는 것은 특정 클래스를 부르지 않기 때문).

### 3.2 채팅 한 턴 시퀀스 (질문 → gateway → chat-service → fmc-agent → 저장 → 화면)

```mermaid
sequenceDiagram
  autonumber
  participant W as fmc-web
  participant G as api-gateway 18080
  participant C as chat-service 8081
  participant DB as PostgreSQL chat
  participant A as fmc-agent 8000
  participant L as LiteLLM chat-small

  W->>G: POST /api/chat/stream {message, mode=operator}
  Note over G: RequestIdWebFilter - X-Request-Id 보존 또는 새 UUID<br/>라우트 chat-stream(order 0) 헤더 전 180초
  G->>C: 같은 경로 그대로 + X-Request-Id
  Note over C: RequestIdFilter → ChatController.stream → ChatStreamService.stream
  C->>DB: ChatStore.startTurn - 대화 확인·생성, 이력 최대 20개, 질문 마스킹 후 user 저장
  C->>A: AgentClient.stream - POST /v1/agent/stream {conversation_id, message, mode, history}
  A-->>C: SSE agent · citation · token ...
  C-->>G: 받은 이벤트 그대로 중계(token 글자 모으기, citation 모으기, 첫 token 시각 TTFT)
  G-->>W: 무버퍼로 바로 전달(streaming-media-types)
  loop 스트림이 열려 있는 동안 15초마다
    C-->>G: ": keep-alive" 주석 줄
  end
  A-->>C: SSE done {route, needs_review, refusal, sql, simulated, latency_ms}
  C->>DB: ChatStore.saveAnswer - assistant 저장(citations, route, executed_sql, ttft, total)
  C-->>G: done + conversation_id + message_id
  G-->>W: done
  opt 제목이 없는 대화의 첫 답변
    C->>L: TitleService.summarizeAsync → SpringAiTitleSummarizer.summarize
    L-->>C: 제목 원문
    C->>DB: ChatStore.saveTitleIfAbsent(20자로 정리)
  end
  Note over C,W: 무응답 60초·한 턴 170초·연결 실패·done 없이 끝 → error 이벤트 {type, code, message, request_id}
```

- 설계서 §4.2 그림은 "done 때 답변 저장"을 화면 전달 뒤에 그렸다. 코드는 **저장을 먼저 하고** 저장으로 얻은 `message_id`를 done에 붙여 보낸다(`ChatStreamService.java:233-246`).

### 3.3 chat 스키마 테이블 (Flyway V1 + V2)

```mermaid
erDiagram
  conversation ||--o{ message : "conversation_id, ON DELETE CASCADE"
  message ||--o| feedback : "message_id, ON DELETE CASCADE"
  conversation {
    UUID conversation_id PK
    VARCHAR mode "operator 하나만 CHECK"
    VARCHAR title "NULL 허용, 첫 답변 뒤 채움"
    TIMESTAMPTZ created_at
    TIMESTAMPTZ updated_at "목록 최근 순 정렬"
  }
  message {
    UUID message_id PK
    UUID conversation_id FK
    VARCHAR role "user 또는 assistant"
    TEXT content "user는 마스킹본"
    JSONB citations "citation 이벤트 배열"
    TEXT_ARRAY route "지나간 노드, 실제 타입 TEXT[]"
    BOOLEAN needs_review
    VARCHAR request_id "64자"
    INTEGER ttft_ms
    INTEGER total_ms
    TEXT executed_sql "V2에서 추가"
    TIMESTAMPTZ created_at
  }
  feedback {
    UUID message_id PK, FK
    VARCHAR rating "up 또는 down"
    VARCHAR reason "500자"
    TIMESTAMPTZ updated_at
  }
```

- 근거: `V1__init.sql:16-47`, `V2__message_executed_sql.sql:8`.
- `feedback`의 기본키가 `message_id`라서 메시지 하나에 피드백은 하나뿐이다. 다시 평가하면 덮어쓴다.

## 4. 핵심 클래스·메서드

### 4.1 api-gateway

| 위치 `파일:줄` | 하는 일 |
|---|---|
| `ApiGatewayApplication.java:24-31` | `@SpringBootApplication` + `main`. 서버를 켠다 |
| `RequestIdWebFilter.java:65-69` | `@Component` + `@Order(Ordered.HIGHEST_PRECEDENCE)`로 가장 먼저 도는 `WebFilter` |
| `RequestIdWebFilter.java:88` | 허용 형식 `[A-Za-z0-9._:-]{1,128}`. 벗어나면 버린다 |
| `RequestIdWebFilter.java:96-143` | `filter`: ID 정하기 → 하위 요청 헤더 덮어쓰기(112-118) → 교환 속성 저장(122) → 응답 헤더, 커밋 직전 다시 맞추기(126-133) → 끝나면 접근 로그(139), Reactor Context에 ID(143) |
| `RequestIdWebFilter.java:147-186` | `logAccess`: `http_method`·`url_path`·`http_status`·`duration_ms`·`route_id`를 로그 필드로 남김 |
| `GatewayErrorHandler.java:75-79` | `WebExceptionHandler` 구현, `@Order(-2)` |
| `GatewayErrorHandler.java:87-139` | `handle`: 응답이 이미 나갔으면 손대지 않음(90-92), 분류 → JSON 본문·헤더 작성 |
| `GatewayErrorHandler.java:143-211` | `classify`: 예외 → 상태·code 결정(아래 표) |
| `GatewayErrorHandler.java:215-219` | `toJson`: `{"code","message","request_id"}` 문자열 조립 |

게이트웨이 오류 형식(`classify`, `GatewayErrorHandler.java:143-211`)

| 상황 | HTTP | code | 줄 |
|---|---|---|---|
| 라우트 응답 타임아웃 초과 | 504 | `UPSTREAM_TIMEOUT` | 150-154, 184-188 |
| 맞는 라우트 없음 | 404 | `NOT_FOUND` | 157-159 |
| 하위 서비스 연결 실패(거부·DNS) | 503 | `UPSTREAM_UNAVAILABLE` | 162-166, 192-196 |
| 연결 뒤 응답이 깨짐(IOException) | 502 | `UPSTREAM_ERROR` | 200-206 |
| 그 밖의 상태 예외 | 원래 상태 | 상태 이름(예: `METHOD_NOT_ALLOWED`) | 169-175 |
| 예상 못 한 오류 | 500 | `INTERNAL` | 210 |

- 하위 서비스가 **스스로 돌려준** 4xx·5xx는 예외가 아니라서 여기 오지 않고 그대로 중계된다(클래스 주석, `TimeoutAndErrorTests.java:81` `upstreamErrorIsPassedThrough`).

### 4.2 chat-service

| 위치 `파일:줄` | 하는 일 |
|---|---|
| `web/ChatController.java:63-71` | `POST /api/chat/stream`, `produces = text/event-stream`, 반환형 `Flux<ServerSentEvent<String>>` |
| `service/ChatStreamService.java:89-96` | `stream`: `startTurn`(DB)을 boundedElastic에서 → `relay` → 클라이언트와 분리 → keep-alive 섞기 |
| `service/ChatStreamService.java:104-119` | `detachFromClient`: 브라우저가 끊어도 상류 구독은 계속(답변 저장 보장) |
| `service/ChatStreamService.java:122-127` | `withKeepAlive`: `Flux.interval`로 주석 줄을 섞고, 본 스트림이 끝나면 멈춤 |
| `service/ChatStreamService.java:129-173` | `relay`: 무응답 한도(140) · 한 턴 한도(142) · done/error에서 멈춤(146) · 이벤트별 처리(148) · done 없이 끝난 경우(150-160) · 예외 → error 이벤트(162-172) |
| `service/ChatStreamService.java:176-211` | `handle`: token 글자 이어 붙이기·TTFT, citation 모으기, error 표시, done이면 `completeTurn` |
| `service/ChatStreamService.java:214-248` | `completeTurn`: done JSON에서 route·needs_review·sql 꺼내기 → `saveAnswer` → done에 `conversation_id`·`message_id` 추가 → 제목 요약 시작 |
| `service/ChatStreamService.java:277-302` | `toErrorEvent`·`errorEvent`: 예외 종류 → `UPSTREAM_TIMEOUT`/`UPSTREAM_ERROR`/`INTERNAL` error 이벤트 |
| `service/AgentClient.java:38-48` | WebClient 생성(연결 타임아웃, base-url) |
| `service/AgentClient.java:51-60` | `stream`: `POST {stream-path}` + `X-Request-Id`, `Accept: text/event-stream`, `bodyToFlux(ServerSentEvent<String>)` |
| `service/ChatStore.java:44-70` | `startTurn`(`@Transactional`): 대화 확인·생성 → 최근 이력 → 질문 마스킹 저장 → `Turn` 반환 |
| `service/ChatStore.java:73-80` | `saveAnswer`: assistant 메시지 저장, 대화 `updated_at` 갱신 |
| `service/ChatStore.java:83-89` | `saveTitleIfAbsent`: 제목이 비어 있을 때만 저장 |
| `service/TitleService.java:37-52` | `summarizeAsync`: 따로 `subscribe()`해서 결과를 기다리지 않음. 실패는 WARN 로그만 |
| `service/TitleService.java:55-67` | `clean`: 첫 줄만, "제목:" 접두·따옴표·마침표 제거, 20자 자르기 |
| `service/SpringAiTitleSummarizer.java:41-50` | `ChatClient.prompt().system().user().options(model, temperature 0.2, maxTokens 40).call().content()` |
| `support/PiiMasker.java:46-54` | `mask`: 이메일 → 주민번호 → 전화번호 순으로 바꾸기 |
| `support/RequestIds.java:28-39` | `resolve`(없으면 UUID, 64자 넘으면 자름), `from`(교환 속성 우선) |
| `web/RequestIdFilter.java:32-47` | 요청 ID를 교환 속성·응답 헤더에 넣고 접근 로그(`/actuator`는 뺌) |
| `web/GlobalExceptionHandler.java:36-74` | `ApiException`·검증 실패·입력 오류·상태 예외·그 밖 예외 → `ApiError` JSON |
| `web/ConversationController.java:131-133` | `blocking`: JPA 호출을 `Mono.fromCallable(...).subscribeOn(boundedElastic)`으로 감쌈 |
| `service/ConversationService.java:89-98` | `putFeedback`: 메시지 없으면 404, assistant가 아니면 400, 있으면 덮어쓰기 |
| `service/ConversationService.java:119-127` | `pageRequest`: page ≥ 0, 1 ≤ size ≤ 50 검사 |
| `domain/Message.java:89-104` | 정적 생성 메서드 `user(...)`·`assistant(...)`. request_id 64자 자르기(85) |
| `domain/Conversation.java:62-64` | `touch`: `updated_at` 갱신 |
| `domain/Feedback.java:39-43` | `overwrite`: 평가·사유·시각 덮어쓰기 |
| `domain/ConversationRepository.java:21-35` | JPQL `exists` 서브쿼리로 피드백 필터(up·down·none) |
| `domain/MessageRepository.java:13,16` | 메서드 이름으로 만드는 쿼리(시간순 전체, 최신순 N개) |
| `config/ChatProperties.java:18-49` | `@ConfigurationProperties(prefix="chat")` record. `@DefaultValue`로 기본값 |

## 5. 데이터 흐름

### 5.1 채팅 질문 한 턴

1. 화면이 `POST /api/chat/stream`에 `{message, mode:"operator", conversation_id?}`를 보낸다.
2. 게이트웨이 `RequestIdWebFilter`가 요청 ID를 정한다(`RequestIdWebFilter.java:102-108`).
3. 라우트 `chat-stream`(order 0)이 먼저 맞는다. 경로를 바꾸지 않고 chat-service로 넘긴다(`application.yml:72-80`).
4. chat-service `RequestIdFilter`가 같은 ID를 교환 속성에 넣는다(`RequestIdFilter.java:33-35`).
5. `@Valid`로 본문을 검사한다. 실패하면 스트림 시작 전에 400 JSON(`Dtos.java:41-46`, `GlobalExceptionHandler.java:41-48`).
6. `ChatStore.startTurn`(`ChatStore.java:45-70`)
   - `conversation_id`가 없으면 새 대화 저장. 있는데 DB에 없으면 400 `CONVERSATION_NOT_FOUND`.
   - 이번 질문 **이전** 메시지를 최신순 20개 가져와 뒤집는다(오래된 것부터).
   - 질문을 `PiiMasker.mask`로 가린 뒤 user 메시지로 저장한다. fmc-agent에도 마스킹본을 보낸다.
7. `AgentClient.stream`이 fmc-agent `POST /v1/agent/stream`을 부른다(`AgentClient.java:51-60`).
8. 받은 이벤트를 이름·data 그대로 내보낸다(`ChatStreamService.java:251-253` `passThrough`).
   - token: `text`를 이어 붙여 답변 원문을 만든다. 첫 token 때 TTFT를 잰다.
   - citation: data JSON을 배열에 모은다.
   - error: 그대로 중계하고 끝낸다. 답변은 저장하지 않는다(user 메시지만 남음).
9. done이 오면 `completeTurn`(`ChatStreamService.java:214-248`)
   - done의 `route`·`needs_review`·`sql`을 꺼낸다. `sql`이 문자열일 때만 `executed_sql`로 저장한다(224-225).
   - `ChatStore.saveAnswer`로 assistant 메시지를 저장한다.
   - done JSON에 `conversation_id`·`message_id`만 더해 내보낸다. 나머지 필드(refusal·clarify·simulated·latency_ms)는 손대지 않는다.
   - 제목이 없던 대화면 `TitleService.summarizeAsync`를 부른다(243-245).
10. 게이트웨이는 `text/event-stream`을 버퍼 없이 바로 넘긴다(`application.yml:29-31, 50, 52-54`).

### 5.2 executed_sql 저장 (V2)

- 계약 `chat.yaml`의 Message `sql`(F2 답변이면 실행한 SQL)을 담는 칼럼이다.
- 칼럼 이름은 `executed_sql`, API 필드 이름은 `sql`이다(`V2__message_executed_sql.sql:5`).
- 저장: done `sql` → `Message.assistant(..., executedSql, ...)`(`Message.java:94-104`).
- 조회: `ConversationService.toDto(Message)`가 `m.getExecutedSql()`을 `MessageDto.sql`로 넣는다(`ConversationService.java:137-140`, `Dtos.java:96`).
- 거절·F1·F3 답변은 `NULL`(V2 주석, 테스트 `relaysRefusalAsNormalDone` `ChatStreamIntegrationTest.java:293`).

### 5.3 REST (대화·메시지·피드백)

- 컨트롤러 → `blocking(...)` → `ConversationService`(`@Transactional`) → Repository → PostgreSQL.
- 목록은 `updated_at DESC`로 정렬한다(`ConversationService.java:61, 126`). 새 메시지가 붙을 때 `Conversation.touch()`로 갱신된다.
- 게이트웨이 라우트는 `chat`(order 1, 10초).

## 6. 엔드포인트

### 6.1 api-gateway 라우팅 표 (`application.yml` 그대로)

| order | 라우트 ID | 조건(predicates) | 대상 `uri` | 필터 | 응답 타임아웃(ms) | 연결 타임아웃(ms) | 줄 |
|---|---|---|---|---|---|---|---|
| 0 | `chat-stream` | `Path=/api/chat/stream`, `Method=POST` | `${CHAT_SERVICE_URL:http://localhost:8081}` | 없음 | `${CHAT_STREAM_RESPONSE_TIMEOUT_MS:180000}` | `${GATEWAY_CONNECT_TIMEOUT_MS:2000}` | 72-80 |
| 1 | `chat` | `Path=/api/chat/**` | `${CHAT_SERVICE_URL:http://localhost:8081}` | 없음 | `${CHAT_RESPONSE_TIMEOUT_MS:10000}` | 2000 | 82-89 |
| 2 | `fmc` | `Path=/api/fmc/**`, `Method=GET` | `${FMC_DATA_URL:http://localhost:8082}` | 없음 | `${FMC_RESPONSE_TIMEOUT_MS:5000}` | 2000 | 91-99 |
| 3 | `fmc-sql` | `Path=/api/fmc/sql`, `Method=POST` | `${FMC_DATA_URL:http://localhost:8082}` | 없음 | `${FMC_SQL_RESPONSE_TIMEOUT_MS:8000}` | 2000 | 101-109 |
| 4 | `fmc-preprocess` | `Path=/api/fmc/preprocess/config`, `Method=PUT` | `${FMC_DATA_URL:http://localhost:8082}` | 없음 | `${FMC_RESPONSE_TIMEOUT_MS:5000}` | 2000 | 111-119 |
| 5 | `demo` | `Path=/api/demo/**`, `Method=GET,POST` | `${FMC_LIVE_URL:http://localhost:8090}` | `StripPrefix=1` | `${DEMO_RESPONSE_TIMEOUT_MS:5000}` | 2000 | 121-131 |
| - | (맞는 라우트 없음) | 그 밖 | - | - | - | - | 404 `NOT_FOUND` JSON |

- `StripPrefix=1`: 경로 앞 한 칸을 떼고 넘긴다. `/api/demo/state` → fmc-live `/demo/state`. 다른 라우트는 경로를 바꾸지 않는다.
- **[최근 변경(W1-P3-06 Q·R, 2026-11-28)] 게이트웨이 코드·설정은 그대로다.** `demo` 라우트는 본문을 해석하지 않고 넘기므로 `POST /api/demo/clear`의 본문이 `{equipment_id?, kind?}`로 넓어져도(kind만·장비만·둘 다·없음) 라우트를 고칠 일이 없다. 본문 의미는 fmc-live가 정한다([L01 §6](W1-P4-L01_fmc-simulator_tracer.md), `live_main.py:300-311`). `/api/fmc/**` 응답의 새 필드(`anomalies`·`faults` 등)도 그대로 통과한다([L02 §6](W1-P4-L02_fmc-data.md)).
- `/api/fmc/**` 대상은 fmc-data(8082)다. fmc-live(8090)로 가는 것은 `/api/demo/**`뿐이다(W1-P3-06 §3-2).
- 라우트에 적힌 `metadata.response-timeout`이 전역 `httpclient.response-timeout`(`${GATEWAY_RESPONSE_TIMEOUT:10s}`, 49줄)을 덮어쓴다.

### 6.2 chat-service

| 메서드 | 경로 | 핸들러 `파일:줄` | 성공 | 오류 |
|---|---|---|---|---|
| POST | `/api/chat/stream` | `web/ChatController.java:63-71` | 200 `text/event-stream` | 400 JSON(시작 전), 시작 뒤에는 `error` 이벤트 |
| POST | `/api/chat/conversations` | `web/ConversationController.java:66-70` | 201 | 400 |
| GET | `/api/chat/conversations?rating&page&size` | `web/ConversationController.java:78-88` | 200 | 400 |
| GET | `/api/chat/conversations/{conversationId}/messages` | `web/ConversationController.java:96-99` | 200 | 404 |
| PUT | `/api/chat/messages/{messageId}/feedback` | `web/ConversationController.java:109-112` | 200 | 400·404 |
| GET | `/api/chat/feedback?rating&page&size` | `web/ConversationController.java:120-129` | 200 | 400 |
| GET | `/healthz` | `web/HealthzController.java:35-40` | 200 `{"status":"ok"}` | 503 `{"status":"down"}` |
| GET | `/actuator/health`, `/liveness`, `/readiness` | Spring Boot actuator(`application.yaml:93-107`) | 200 | 503 |
| GET | `/v3/api-docs`, `/swagger-ui/index.html` | springdoc(`application.yaml:114-124`) | 200 | - |

- `/healthz`·actuator·swagger는 게이트웨이 라우트에 없다. 게이트웨이로 부르면 404다(`RoutingTests.java:205-207`). 서비스 포트로 직접 부른다.

### 6.3 SSE 이벤트 5종 (`ChatStreamService.java:63-67`)

| 이벤트 | chat-service가 하는 일 |
|---|---|
| `agent` | 그대로 중계(default 분기, 206-209) |
| `citation` | 모아서 `citations` JSONB로 저장, 그대로 중계 |
| `token` | `text`를 이어 붙여 `content`로 저장, 그대로 중계 |
| `done` | 저장 후 `conversation_id`·`message_id`를 더해 중계 |
| `error` | 그대로 중계하고 끝. chat-service가 직접 만들 때도 같은 필드 `{type, code, message, request_id}` |

## 7. 설정 · 환경 변수

비밀 값은 적지 않는다. `dev-up.sh`는 K8s Secret에서 읽어 환경 변수로만 넘긴다(`dev-up.sh:46-49`).

### 7.1 api-gateway (`application.yml`)

| 이름 | 기본값 | dev-up.sh 값 | 의미 |
|---|---|---|---|
| `SERVER_PORT` | `8080` | `18080` | 게이트웨이 포트(호스트 8080은 다른 클러스터 LB가 씀, `dev-up.sh:14`) |
| `CHAT_SERVICE_URL` | `http://localhost:8081` | `http://127.0.0.1:8081` | chat-stream·chat 대상 |
| `FMC_DATA_URL` | `http://localhost:8082` | `http://127.0.0.1:8082` | fmc·fmc-sql·fmc-preprocess 대상 |
| `FMC_LIVE_URL` | `http://localhost:8090` | `http://127.0.0.1:8090` | demo 대상 |
| `CHAT_STREAM_RESPONSE_TIMEOUT_MS` | `180000` | - | 스트림 응답 헤더를 기다리는 한도 |
| `CHAT_RESPONSE_TIMEOUT_MS` | `10000` | - | chat REST |
| `FMC_RESPONSE_TIMEOUT_MS` | `5000` | - | fmc·fmc-preprocess |
| `FMC_SQL_RESPONSE_TIMEOUT_MS` | `8000` | - | fmc-sql(문장 제한 5초 + 여유) |
| `DEMO_RESPONSE_TIMEOUT_MS` | `5000` | - | demo |
| `GATEWAY_CONNECT_TIMEOUT_MS` | `2000` | - | 연결 한도(전역·라우트 공통) |
| `GATEWAY_RESPONSE_TIMEOUT` | `10s` | - | 라우트에 값이 없을 때 쓰는 전역 응답 한도 |
| `CORS_ALLOWED_ORIGINS` | `http://localhost:5183` | `http://localhost:5183,http://127.0.0.1:5183` | 허용 출처(쉼표로 여러 개) |
| `LOG_FORMAT` · `LOG_LEVEL` · `LOG_LEVEL_APP` | `ecs` · `INFO` · `INFO` | - | JSON 로그 형식·레벨 |
| `SHUTDOWN_TIMEOUT` | `20s` | - | 정상 종료 대기 |

고정값(환경 변수 아님): `server.compression.enabled=false`, `httpclient.compression=false`, `streaming-media-types=[text/event-stream, application/x-ndjson]`, CORS `allowed-methods=GET,POST,PUT,OPTIONS`, `exposed-headers=X-Request-Id`, `spring.reactor.context-propagation=auto`.

### 7.2 chat-service (`application.yaml`)

| 이름 | 기본값 | dev-up.sh 값 | 의미 |
|---|---|---|---|
| `SERVER_PORT` | `8081` | `8081` | 서비스 포트 |
| `DB_URL` | 클러스터 주소 `...fmc-store.svc.cluster.local:5432/fmc` | `jdbc:postgresql://127.0.0.1:15432/fmc` | PostgreSQL(port-forward) |
| `DB_USER` | `postgres` | - | DB 사용자 |
| `POSTGRES_PASSWORD` | 빈 값 | Secret에서 읽음 | DB 비밀번호(값 출력 금지) |
| `AGENT_URL` | `http://fmc-agent.fmc-app.svc.cluster.local:8000` | `http://127.0.0.1:8000` | fmc-agent 주소 |
| `AGENT_STREAM_PATH` | `/v1/agent/stream` | - | fmc-agent 스트림 경로 |
| `AGENT_IDLE_TIMEOUT` | `60s` | - | 이벤트 사이 무응답 한도 → `UPSTREAM_TIMEOUT` |
| `AGENT_TURN_TIMEOUT` | `170s` | - | 한 턴 전체 한도 → `UPSTREAM_TIMEOUT` |
| `AGENT_CONNECT_TIMEOUT` | `2s` | - | fmc-agent 연결 한도 |
| `STREAM_KEEP_ALIVE` | `15s` | - | `: keep-alive` 간격 |
| `AI_GATEWAY_URL` | `http://ai-gateway.ai.svc.cluster.local:4000` | `http://127.0.0.1:14001` | LiteLLM(OpenAI 호환) |
| `LITELLM_MASTER_KEY` | 자리표시 값(실제 키 아님) | Secret에서 읽음 | LiteLLM 키(값 출력 금지) |
| `TITLE_MODEL` | `chat-small` | - | 제목 요약 모델 별칭 |
| `TITLE_ENABLED` | `true` | - | 제목 요약 켜기 |
| `LOG_FORMAT` | `logstash` | - | JSON 로그 형식 |

고정값: `chat.agent.history-size=20`, `chat.title.max-chars=20`, `spring.ai.openai.timeout=20s`·`max-retries=1`, `spring.jpa.hibernate.ddl-auto=validate`, `spring.jackson.property-naming-strategy=SNAKE_CASE`, Flyway `default-schema=chat`·`baseline-on-migrate=true`·`baseline-version=0`.

타임아웃 순서(설계서 §3.3): fmc-agent 150초 < chat-service 한 턴 170초 < 게이트웨이 180초. 바깥이 더 길어야 화면이 빈 화면 대신 done·error를 받는다.

## 8. 실행 · 시험 방법

> 이 문서를 쓰면서 빌드·테스트를 실행하지 않았다. 지난 실행 결과는 [W1-P4-02_검증_chat-service.md](../W1-P4-02_검증_chat-service.md), [W1-P4-02_검증_api-gateway.md](../W1-P4-02_검증_api-gateway.md)를 본다.

### 8.1 api-gateway

```bash
cd jang_retail-chatbot/실습산출물/1주차/app/services/api-gateway
./gradlew test            # Docker 필요 없음. 하위 서비스는 WireMock 스텁(GatewayTestBase)
./gradlew test --tests 'com.fmc.gateway.RoutingTests'   # 한 클래스만
./gradlew bootJar         # build/libs/api-gateway-0.1.0.jar
```

- `GatewayTestBase`가 WireMock 서버 3대(CHAT·FMC·DEMO)를 띄우고 `CHAT_SERVICE_URL` 등을 스텁 주소로 바꾼다(`GatewayTestBase.java:33-60`).

### 8.2 chat-service

```bash
cd jang_retail-chatbot/실습산출물/1주차/app/services/chat-service
./gradlew test            # Docker 필요. Testcontainers가 postgres:18.7 컨테이너를 띄움
./gradlew test --tests 'com.fmc.chat.ChatStreamIntegrationTest'
./gradlew bootJar         # build/libs/chat-service-0.1.0.jar
```

- Testcontainers: 테스트 때 Docker 컨테이너를 잠깐 띄워 진짜 DB로 시험하게 해 주는 라이브러리.
  - 이미지 `postgres:18.7`(`TestcontainersConfiguration.java:17`). `@ServiceConnection`이 DB 주소를 컨테이너로 바꾼다.
  - `TESTCONTAINERS_RYUK_DISABLED=true`(`build.gradle:63`): 정리용 보조 컨테이너 이미지를 따로 받지 않는다.
- 가짜 fmc-agent는 `support/StubOrchestrator`(Reactor Netty). 테스트에서는 한도를 줄인다: 무응답 1초, 한 턴 4초, keep-alive 300ms(`IntegrationTestBase.java:34-37`).
- 제목 요약기는 `@MockitoBean`으로 바꿔 LiteLLM 없이 돈다(`IntegrationTestBase.java:47-54`).
- `PiiMaskerTest`·`TitleServiceTest`는 Spring 없이 도는 단위 테스트다.

### 8.3 로컬에서 함께 띄우기

```bash
cd jang_retail-chatbot/실습산출물/1주차
bash app/scripts/dev-up.sh      # port-forward + 서비스 5개. 두 jar는 미리 bootJar로 만들어 둬야 함
bash app/scripts/dev-down.sh    # 정리
```

- 게이트웨이를 거쳐 스트림 보기(`-N`: curl이 버퍼링하지 않고 바로 출력)

```bash
curl -N -H 'Content-Type: application/json' -H 'X-Request-Id: demo-1' \
  -d '{"message":"EQP-03 데이터가 안 들어와요","mode":"operator"}' \
  http://127.0.0.1:18080/api/chat/stream
```

- chat-service에 직접: 같은 명령에서 포트만 `8081`(README §실행·테스트와 같음).
- Swagger UI: `http://127.0.0.1:8081/swagger-ui/index.html`(게이트웨이 경유 아님).

## 9. 헷갈리기 쉬운 점

### 9.1 Spring 초보 관점

| 주제 | 이 코드에서 실제로 쓰는 것 |
|---|---|
| WebFlux vs MVC | 두 서비스 모두 **WebFlux**(비동기·논블로킹 웹 스택)다. chat-service `spring-boot-starter-webflux`(`build.gradle:35`), gateway `spring-cloud-starter-gateway-server-webflux`. `@RestController`·`@PostMapping`은 MVC와 같아 보이지만 반환형이 `Mono`·`Flux`다 |
| `Mono` · `Flux` | `Mono`는 값 0~1개, `Flux`는 0~N개가 나중에 오는 흐름. 구독(subscribe)해야 실행된다. 컨트롤러가 돌려주면 WebFlux가 구독한다 |
| SseEmitter를 안 쓴다 | `SseEmitter`는 MVC용이다. 여기서는 `Flux<ServerSentEvent<String>>`을 반환하면 WebFlux가 SSE로 써 준다(`ChatController.java:65`) |
| WebFlux 안의 JPA | JPA는 블로킹(결과가 올 때까지 스레드를 붙잡음)이다. 이벤트 루프 스레드를 막지 않으려고 `Schedulers.boundedElastic()`에서 돌린다(`ConversationController.java:131-133`, `ChatStreamService.java:93, 235`) |
| 따로 구독하는 작업 | `TitleService`는 `.subscribe(...)`를 직접 불러 결과를 기다리지 않는다(`TitleService.java:47`). 그래서 제목 요약 실패가 스트림을 깨지 않는다 |
| 스트림 시작 뒤의 오류 | 첫 이벤트가 나가면 HTTP 200이 이미 확정된다. 그 뒤 오류는 상태 코드로 못 알리고 `error` 이벤트로 알린다. 게이트웨이도 `isCommitted()`면 손대지 않는다(`GatewayErrorHandler.java:90-92`) |
| 게이트웨이 응답 타임아웃 | `response-timeout`은 **응답 헤더가 올 때까지**만 잰다. 헤더 뒤 긴 스트림·긴 간격으로는 끊지 않는다(`SseTimeoutSemanticsTests.java:153, 162`). 스트림 마감은 chat-service의 60초·170초 한도가 맡는다 |
| 라우트 순서 | `order`가 작을수록 먼저 본다. `GET /api/chat/stream`은 `Method=POST`에 안 맞아 `chat` 라우트(10초)로 간다(`RoutingTests.java:194-201`) |
| WebFilter vs GlobalFilter | 게이트웨이 `GlobalFilter`는 라우트가 맞은 요청에만 돈다. 404·CORS 거부에도 요청 ID를 붙이려고 `WebFilter`를 썼다(`RequestIdWebFilter.java` 클래스 주석) |
| 오류 처리기 두 종류 | gateway는 `WebExceptionHandler` + `@Order(-2)`(기본 처리기 -1보다 먼저). chat-service는 `@RestControllerAdvice` + `@ExceptionHandler` |
| 변경 감지 | `startTurn` 안 `conversation.touch()`는 `save()`를 다시 부르지 않는다. `@Transactional` 안에서 엔티티 값을 바꾸면 커밋 때 UPDATE가 나간다(`ChatStore.java:67`) |
| Flyway + `ddl-auto=validate` | 테이블은 Flyway SQL이 만들고, Hibernate는 엔티티와 테이블이 맞는지만 검사한다. 엔티티에 칼럼을 더하면 SQL 파일도 새로 만들어야 한다(V2가 그 예) |
| record | DTO·설정을 `record`로 썼다. 필드·생성자·getter가 자동으로 생긴다. getter 이름은 `getX()`가 아니라 `x()`다(예: `props.agent().idleTimeout()`) |
| Jackson 3 | Spring Boot 4라 `JsonMapper`·`JsonNode`가 `tools.jackson.*` 패키지다(`ChatStreamService.java:25-29`). 어노테이션 `@JsonProperty`는 여전히 `com.fasterxml.jackson.annotation`(`Dtos.java:8-9`) |
| 안 쓰는 파라미터 | `ChatController.stream`의 `requestIdHeader`는 코드에서 쓰지 않는다. Swagger 문서에 헤더를 보이게 하려는 것이다. 실제 값은 `RequestIds.from(exchange)`로 읽는다(`ChatController.java:67-70`) |

### 9.2 코드·문서가 서로 안 맞는 곳 (읽다가 발견)

| 위치 | 내용 |
|---|---|
| `api-gateway/README.md:18, 20, 28-35` | 라우트를 3개(`chat-stream`·`chat`·`fmc`)로, `/api/fmc/**`를 "GET만"으로 적었다. `application.yml`은 6개(`fmc-sql`·`fmc-preprocess`·`demo` 추가)다. README 환경 변수 표에도 `FMC_LIVE_URL`·`FMC_SQL_RESPONSE_TIMEOUT_MS`·`DEMO_RESPONSE_TIMEOUT_MS`가 없다 |
| 설계서 W1-P3-01 §2.1·§2.2 | 같은 이유로 "`/api/fmc/**`는 GET만 통과"라고 적혀 있다. W1-P3-06 §3에서 POST `/sql`·PUT `/preprocess/config`를 열었다 |
| `RequestIdWebFilter.java:88` vs `support/RequestIds.java:22, 33` | 게이트웨이는 128자까지 통과시키고, chat-service는 64자로 자른다(DB `request_id VARCHAR(64)`). 65~128자 ID는 게이트웨이 로그와 chat-service 로그·DB 값이 달라진다. chat-service는 문자 형식 검사도 하지 않는다 |
| `ChatStreamService.java:233-246` vs 설계서 §4.2 | 그림은 화면 전달 뒤에 저장, 코드는 저장 뒤에 done 전달 |
| `service/TitleService.java:46-49` | 이미 제목이 있어 저장하지 않은 경우 `""`로 바꾼 뒤에도 "대화 제목 저장 … title=" INFO 로그를 남긴다 |
| `domain/MessageRepository.java:13` vs `:16` | 화면 조회는 `created_at, id` 순, fmc-agent에 보내는 이력은 `created_at`만으로 정렬한다. 같은 시각 메시지는 순서가 다를 수 있다 |
| `config/OpenApiConfig.java:50, 53` vs `dev-up.sh:14` | Swagger 설명의 게이트웨이 입구는 `http://fmc.localhost:8080`(클러스터 Ingress, ADR-004), 호스트 실행은 `18080`. 실행 방식에 따라 입구가 다르다 |
| `RequestIdTests.java:85` | 메서드 이름 `stubCatalog`가 남아 있다(복사 원본의 이름). 실제로는 fmc-data 스텁이다 |
| error 턴의 이력 | 상류 `error`·타임아웃이면 user 메시지만 저장되고 assistant는 없다(`ChatStreamIntegrationTest.java:194-210`). 브라우저가 끊긴 경우만 끝까지 읽어 저장한다(`ChatStreamService.java:104-119`) |

## 10. 스스로 확인해 볼 질문

| 번호 | 질문 | 답을 찾을 곳 |
|---|---|---|
| Q1 | `GET /api/chat/stream`을 보내면 어느 라우트로 가고 응답 한도는 몇 초인가? | `application.yml:72-89`, `RoutingTests.java:194-201` |
| Q2 | 화면이 `X-Request-Id: bad value with spaces`를 보내면 하위 서비스는 어떤 ID를 받나? | `RequestIdWebFilter.java:88, 102-118`, `RequestIdTests.java:171` |
| Q3 | fmc-agent가 token 하나 뒤 60초 동안 아무것도 안 보내면 화면은 무엇을 받나? DB에는 무엇이 남나? | `ChatStreamService.java:140, 162-172, 277-281`, `ChatStreamIntegrationTest.java:235` |
| Q4 | 브라우저 탭을 스트림 중간에 닫아도 답변이 저장되는 이유는? | `ChatStreamService.java:104-119`, `ChatStreamIntegrationTest.java:361` |
| Q5 | done 이벤트의 `message_id`는 언제 붙나? 저장 전인가 후인가? | `ChatStreamService.java:233-246` |
| Q6 | LiteLLM이 꺼져 있으면 채팅 스트림도 실패하나? | `TitleService.java:41-51`, `ChatStreamIntegrationTest.java:401` |
| Q7 | 질문에 들어간 `1500.1234`(센서 값)는 왜 전화번호로 가려지지 않나? | `PiiMasker.java:16-17, 39` |
| Q8 | done의 `sql`은 어느 칼럼에 저장되고, 메시지 조회 API에서는 어떤 이름으로 나오나? | `V2__message_executed_sql.sql:5-8`, `ChatStreamService.java:224-225`, `ConversationService.java:137-140`, `Dtos.java:96` |
| Q9 | 컨트롤러에서 JPA를 바로 부르지 않고 `blocking(...)`으로 감싸는 이유는? | `ConversationController.java:131-133`, `ChatStore.java:22-25` |
| Q10 | 게이트웨이 `chat-stream` 180초 한도는 3분 넘게 이어지는 스트림을 끊나? | `SseTimeoutSemanticsTests.java:140-168`, 설계서 §2.2 |
| Q11 | `DELETE /api/fmc/equipment`를 게이트웨이로 보내면 어떤 응답이 오나? | `application.yml:91-119`, `RoutingTests.java:54`, `GatewayErrorHandler.java:157-159` |
| Q12 | 같은 답변에 피드백을 두 번 남기면 행이 몇 개 생기나? | `V1__init.sql:41-46`, `ConversationService.java:95-97`, `ConversationApiIntegrationTest.java:95` |
