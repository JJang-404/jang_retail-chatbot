# W1-P4-02 검증 — A) api-gateway

| 항목 | 내용 |
|---|---|
| 문서 ID | W1-P4-02 검증(api-gateway 부분) — 본 세션이 `W1-P4-02_검증.md`에 합친다 |
| 주차·단계 | 1주차 · P4 개발 |
| 작성일 | 2026-11-27 |
| 입력(근거) | 과제 [FMC_1주차_실습_프롬프트.md](../../../실습자료/FMC_1주차_실습_프롬프트.md) W1-P4-02 [요청] 1·4·5, [W1-P3-01 아키텍처설계서](../P3_설계/W1-P3-01_아키텍처설계서.md) §2·§3.3, 계약 [chat.yaml](../P3_설계/api/chat.yaml)·[fmc-data.yaml](../P3_설계/api/fmc-data.yaml), 리테일 [api-gateway](../../../../실습산출물/1주차/app/services/api-gateway/) |
| 상태 | 검증 |

## 0. 과제 요구 → 위치

| # | 과제 [요청] | 구현 위치 | 시험 |
|---|---|---|---|
| 1 | 라우트 `/api/chat/**`, `/api/fmc/**` | [application.yml](../app/services/api-gateway/src/main/resources/application.yml) `routes` (chat-stream·chat·fmc) | `RoutingTests`, `OpenApiContractRoutingTests` |
| 1 | CORS | 같은 파일 `globalcors` (기본 `http://localhost:5183`) | `CorsAndHealthTests` |
| 1 | `X-Request-Id` | [RequestIdWebFilter.java](../app/services/api-gateway/src/main/java/com/fmc/gateway/RequestIdWebFilter.java) (리테일 코드 그대로) | `RequestIdTests`, `SseStreamingTests` |
| 1 | 경로별 타임아웃(SSE 무버퍼·길게) | `metadata.response-timeout` 180초/10초/5초, `streaming-media-types`, `server.compression.enabled=false` | `TimeoutAndErrorTests`, `SseStreamingTests`, `SseTimeoutSemanticsTests` |
| 1 | actuator health | `management.*` → `/actuator/health{,/liveness,/readiness}` | `CorsAndHealthTests.healthProbes`, jar 실행 |
| 4 | JSON 구조화 로그(requestId) | `logging.structured.format.console=ecs` + MDC `requestId` | `RequestIdTests`(로그 `"requestId":"…"` 확인), jar 실행 로그 |
| 4 | 환경 변수 설정 | 모든 대상·타임아웃·CORS·로그 값이 `${ENV:기본값}` — [README §3](../app/services/api-gateway/README.md) | `GatewayTestBase`가 `CHAT_SERVICE_URL`·`FMC_DATA_URL` 주입 |
| 5 | 계약 대조 | §3 아래 표 | `OpenApiContractRoutingTests` (`build/contract-table.md` 생성) |

출처(J-6): 리테일 `실습산출물/1주차/app/services/api-gateway` 복사(build/·.gradle/·.omc/ 제외). 리테일 폴더는 고치지 않음(`git status` 변경 0). 각 Java·설정 파일 첫 줄에 출처 주석.

## 1. 실행 명령

```bash
cd jang_retail-chatbot/실습산출물/1주차/app/services/api-gateway
./gradlew --no-daemon clean test bootJar
# 스모크: 하위 서비스 없이 jar 실행
SERVER_PORT=18080 FMC_DATA_URL=http://127.0.0.1:1 java -jar build/libs/api-gateway-0.1.0.jar &
curl -i localhost:18080/actuator/health/readiness
curl -i -H 'X-Request-Id: smoke-001' localhost:18080/api/fmc/equipment
curl -o /dev/null -w '%{http_code}\n' -X POST localhost:18080/api/fmc/alerts
```

환경: macOS, OpenJDK 21.0.13 (Microsoft), Gradle wrapper 9.8.2, Spring Boot 4.1.2, Spring Cloud 2025.1.4(리테일 build.gradle과 같은 버전).

## 2. 결과

| 검증 항목 | 기준 | 결과 | 증적 |
|---|---|---|---|
| 빌드·테스트 | `./gradlew test bootJar` 성공 | **PASS** — BUILD SUCCESSFUL in 51s, 테스트 **49개 통과 / 실패 0 / 건너뜀 0**, `build/libs/api-gateway-0.1.0.jar`(52 MB) | `build/test-results/test/*.xml` 9개 클래스 |
| 라우트 chat-stream | `POST /api/chat/stream` → chat-service, chat보다 먼저 | PASS | `RoutingTests` 접근 로그 `route=chat-stream` |
| 라우트 chat | `/api/chat/**` → chat-service, 경로·쿼리 무변환 | PASS | `RoutingTests.chatRoute` |
| 라우트 fmc | `GET /api/fmc/**` → fmc-data, 경로·쿼리 무변환 | PASS | `RoutingTests.fmcRoute` (`?equipment_id=EQP-03&limit=50` 그대로) |
| fmc GET만 | POST·PUT·DELETE·PATCH `/api/fmc/alerts` → 404 JSON, fmc-data 호출 0 | PASS (4/4) | `RoutingTests.fmcWriteMethodsAreNotRouted`, jar 실행 `POST → 404` |
| 리테일 전용 경로 삭제 | `/api/catalog/**`·`/api/docs/**`·`/healthz` → 404 | PASS (4/4) | `RoutingTests.noRouteReturns404Json` |
| 응답 타임아웃 fmc 5초 | 6.5초 지연 → 504 `UPSTREAM_TIMEOUT`, 4초 지연 → 200 | PASS — 504까지 **5,013 ms** | `TimeoutAndErrorTests` |
| 응답 타임아웃 chat 10초 | 11.5초 지연 → 504 | PASS — **10,039 ms** | `TimeoutAndErrorTests.chatTimeoutReturns504Json` |
| 응답 타임아웃 chat-stream 180초 | 설정값 180000 ms | 설정 확인 + 의미 실측(아래 §2.1). 180초 그대로 기다리는 시험은 안 함 | application.yml |
| SSE 무버퍼 | 시간차 이벤트 3개가 따로 도착(간격 ≥ 200 ms), `Content-Encoding` 없음 | PASS | `SseStreamingTests` |
| X-Request-Id | 없으면 UUID 생성, 있으면 보존, 하위·응답·로그에 같은 값, 위험 값 교체, 응답 헤더 1개 | PASS (4/4) | `RequestIdTests` |
| 오류 JSON | 404·502·503·504가 `{code, message, request_id}` | PASS | `RoutingTests`, `TimeoutAndErrorTests`, `UpstreamUnavailableTests`, jar 실행 503 |
| CORS | 5183 허용(POST·PUT preflight, GET 실제 요청, `X-Request-Id` 노출), 다른 출처 403·하위 호출 0 | PASS (5/5) | `CorsAndHealthTests` |
| 헬스 | `/actuator/health`·`liveness`·`readiness` 200 UP | PASS | 테스트 + jar 실행 `HTTP/1.1 200 OK {"status":"UP"}` |
| JSON 로그 | ECS 한 줄 JSON에 `requestId` 필드 | PASS | jar 실행 로그: `"message":"GET /api/fmc/equipment -> 503 (132 ms, route=fmc)","requestId":"smoke-001","http_method":"GET",…` |
| 계약 대조 | 불일치 0 | **PASS — 11행 중 불일치 0** | §3 |
| R-1 버전 고정 | 리테일 build.gradle 버전 유지 | PASS — Boot 4.1.2·Cloud 2025.1.4·dependency-management 1.1.7·WireMock 3.13.2·Gradle 9.8.2. springdoc 3.2.0은 **삭제**(Swagger 라우트 없음) | build.gradle |
| R-4 설정 키 | 공식 문서 확인 또는 확인 필요 표시 | PASS — 리테일 W1-P4-02(2026-11-14)에서 확인한 키만 사용, 출처 URL을 application.yml 머리 주석에 적음. 새 키 없음(`Method=GET` 조건만 추가, 출처 URL 기재) | application.yml 1~22행 |

### 2.1 설계서 §2.2 "확인 필요" 해소 — SSE에서 `response-timeout`의 의미

라우트 타임아웃을 1.5초로 줄인 별도 컨텍스트(`SseTimeoutSemanticsTests`, 하위는 JDK HttpServer)에서 실측:

| 시나리오 | 하위 동작 | 결과 |
|---|---|---|
| late-headers | 헤더 2.5초 늦음 | 504 `UPSTREAM_TIMEOUT` |
| steady | 헤더 즉시, 이벤트 4개 1초 간격 | 4개 모두 도착 `[22, 1025, 2026, 3029] ms` — 전체 3초 > 1.5초여도 안 끊김 |
| idle-gap | 헤더 즉시, 이벤트 1 → 3초 쉼 → 이벤트 2 | 2개 모두 도착 `[29, 3027] ms` — 간격 3초 > 1.5초여도 안 끊김 |

**결론: `response-timeout`은 '하위 응답 헤더가 올 때까지'만 잰다.** 전체 시간도, 읽기 간격도 아니다.

- 180초는 "chat-service가 SSE 헤더를 보내기까지"의 한도다. chat-service가 헤더를 먼저 보내면 그 뒤 스트림은 게이트웨이가 끊지 않는다.
- 한 턴 마감은 게이트웨이가 아니라 fmc-agent 150초 마감(§3.3)과 chat-service가 책임진다. 15초 keep-alive는 게이트웨이 타임아웃용이 아니라 Ingress·브라우저 유휴 끊김 방지용이다.
- 설계서 §2.2·§3.3 표의 "api-gateway chat-stream 180초 → 게이트웨이 504"는 "헤더 전 180초"로 고쳐야 한다(본 세션 반영 필요 — 이 에이전트는 P3 문서를 고치지 않음).

## 3. 계약 대조표 (엔드포인트 | 계약 | 구현 | 일치)

`OpenApiContractRoutingTests`가 계약 복사본(원본과 바이트 비교 PASS)의 operation마다 실제 요청을 보내 만든 표(`build/contract-table.md`)다.

| 엔드포인트 | 계약 | 구현(게이트웨이 실측) | 일치 |
|---|---|---|---|
| POST `/api/chat/stream` | chat.yaml (streamChat) | 라우트 `chat-stream`(180초) → chat-service 같은 메서드·경로, X-Request-Id 전달, 200 중계 | 일치 |
| POST `/api/chat/conversations` | chat.yaml (createConversation) | 라우트 `chat`(10초) → chat-service 〃 | 일치 |
| GET `/api/chat/conversations` | chat.yaml (listConversations) | 라우트 `chat` → chat-service 〃 | 일치 |
| GET `/api/chat/conversations/{conversationId}/messages` | chat.yaml (listMessages) | 라우트 `chat` → chat-service 〃 | 일치 |
| PUT `/api/chat/messages/{messageId}/feedback` | chat.yaml (putFeedback) | 라우트 `chat` → chat-service 〃 | 일치 |
| GET `/api/chat/feedback` | chat.yaml (listFeedback) | 라우트 `chat` → chat-service 〃 | 일치 |
| GET `/api/fmc/equipment` | fmc-data.yaml (listEquipmentStatus) | 라우트 `fmc`(5초, GET만) → fmc-data 〃 | 일치 |
| GET `/api/fmc/equipment/{equipmentId}/path` | fmc-data.yaml (getPathStatus) | 라우트 `fmc` → fmc-data 〃 | 일치 |
| GET `/api/fmc/equipment/{equipmentId}/judgement` | fmc-data.yaml (getJudgement) | 라우트 `fmc` → fmc-data 〃 | 일치 |
| GET `/api/fmc/alerts` | fmc-data.yaml (listAlerts) | 라우트 `fmc` → fmc-data 〃 | 일치 |
| GET `/healthz` | fmc-data.yaml (fmcDataHealth, 클러스터 안 프로브) | 게이트웨이 라우트 없음 → 404 `NOT_FOUND`, 하위 호출 0 | 일치(게이트웨이 비노출) |

불일치 0 → PASS. 이 표는 게이트웨이 라우팅만 대조한다. 각 서비스가 계약대로 응답하는지는 B(chat-service)·C(fmc-data) 검증이 맡는다.

## 4. 실패·재시도 기록 (R-7)

| 회차 | 내용 | 원인 | 조치 |
|---|---|---|---|
| 1 | 전체 `test bootJar` | — | 48개 통과(이때 SSE 의미 시험은 2개), BUILD SUCCESSFUL |
| 2 | `SseTimeoutSemanticsTests` 간격 시험 1개 실패(504) | WireMock `withChunkedDribbleDelay(2, 6000)`가 **첫 조각과 함께 헤더도 약 3초 늦게** 보냄 → 헤더 지연 시나리오가 되어 버림(시험 설계 오류, 게이트웨이 문제 아님) | 하위를 JDK 내장 HttpServer로 바꿔 헤더 즉시·간격 정확히 제어 |
| 3 | 같은 클래스 재실행 → 전체 `clean test bootJar` | — | 3/3 통과, 전체 49/49 통과 |

## 5. 실행하지 않은 것·남은 일

| 항목 | 상태 | 비고 |
|---|---|---|
| 실제 chat-service·fmc-data와 연동 | 안 함 | 하위는 WireMock·JDK HttpServer 스텁. 통합은 배포 단계(W1-P6·P7) |
| chat-stream 180초 실시간 대기 시험 | 안 함 | 의미는 §2.1 축소 시험으로 확인. 값은 설정으로만 확인 |
| Docker 이미지 빌드 | 안 함 | Dockerfile은 리테일 그대로(이미지 이름만 `fmc/api-gateway:0.1.0`). W1-P6 |
| K8s Deployment env | 없음 | `CHAT_SERVICE_URL`·`FMC_DATA_URL`은 기본값이 로컬 주소 → 매니페스트에서 클러스터 주소를 반드시 줘야 함(README §3) |
| `app/VERSIONS.md` 행 추가 | 안 함(이 에이전트 범위 밖) | 본 세션이 api-gateway 행 추가: Java 21 · Spring Boot 4.1.2 · Spring Cloud 2025.1.4 · io.spring.dependency-management 1.1.7 · Gradle 9.8.2 · WireMock 3.13.2(테스트) — 모두 리테일과 같음, springdoc 쓰지 않음 |
| 설계서 §2.2·§3.3 문구 | 안 함(P3 문서) | §2.1 결론대로 "헤더까지 180초"로 고치고 §2.2 확인 필요 항목 닫기 |
| `/healthz` 별칭 | 두지 않음 | 설계서 §3 #10: Spring 서비스는 actuator readiness 사용 |
