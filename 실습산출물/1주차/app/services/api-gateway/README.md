# api-gateway (FMC) — 사용자 관문 (Spring Cloud Gateway)

| 항목 | 내용 |
|---|---|
| 문서 ID | W1-P4-02 / api-gateway README |
| 주차·단계 | 1주차 · P4 개발 |
| 작성일 | 2026-11-27 |
| 입력(근거) | [W1-P3-01 아키텍처설계서](../../../P3_설계/W1-P3-01_아키텍처설계서.md) §2·§3.3, [chat.yaml](../../../P3_설계/api/chat.yaml)·[fmc-data.yaml](../../../P3_설계/api/fmc-data.yaml), 리테일 [api-gateway](../../../../../../실습산출물/1주차/app/services/api-gateway/) |
| 상태 | 검증 |

> 출처(J-6): 리테일 `실습산출물/1주차/app/services/api-gateway`를 복사해 고쳤다. 빌드 버전은 리테일과 같다(Java 21 · Spring Boot 4.1.2 · Spring Cloud 2025.1.4 · Gradle 9.8.2 · WireMock 3.13.2).
> 검증 기록: [W1-P4-02_검증_api-gateway.md](../../../P4_개발/W1-P4-02_검증_api-gateway.md)

## 1. 리테일에서 바꾼 것

| 항목 | 리테일 | FMC |
|---|---|---|
| 라우트 | docs-chat·docs-catalog·api-root-redirect·chat-stream·chat·catalog | chat-stream·chat·fmc (설계서 §2.1) |
| chat-stream 응답 타임아웃 | 120초 | 180초(§3.3 예산) |
| 조회 서비스 | `/api/catalog/**` → catalog-service | `/api/fmc/**` **GET만** → fmc-data (다른 메서드 404) |
| Swagger 통합 UI | springdoc 3.2.0 | 삭제(§2.1 "1주차 FMC에서 두지 않는다") |
| CORS 기본 출처 | `http://localhost:5173` | `http://localhost:5183`(fmc-web Vite) |
| 대상 주소 기본값 | 클러스터 DNS | 로컬 주소. 클러스터 주소는 Deployment env로 준다 |
| 패키지 | `com.retail.gateway` | `com.fmc.gateway` |

요청 ID 필터(`RequestIdWebFilter`)·오류 JSON(`GatewayErrorHandler`)은 코드 그대로다.

## 2. 라우팅

| 라우트 ID | 조건 | 대상(환경 변수) | 응답 타임아웃 | 연결 타임아웃 |
|---|---|---|---|---|
| `chat-stream` (order 0) | `Path=/api/chat/stream` + `Method=POST` | `CHAT_SERVICE_URL` | 180초 | 2초 |
| `chat` (order 1) | `Path=/api/chat/**` | `CHAT_SERVICE_URL` | 10초 | 2초 |
| `fmc` (order 2) | `Path=/api/fmc/**` + `Method=GET` | `FMC_DATA_URL` | 5초 | 2초 |
| (없음) | 그 밖 | - | - | 404 JSON `NOT_FOUND` |

경로 변환 없음. 응답 타임아웃은 **하위 응답 헤더가 올 때까지**만 잰다 — 헤더 뒤 SSE 스트림 길이·이벤트 간격은 제한하지 않는다(`SseTimeoutSemanticsTests` 실측).

## 3. 환경 변수

| 변수 | 기본값(로컬) | K8s에서 줄 값(설계서 §1) |
|---|---|---|
| `SERVER_PORT` | `8080` | `8080` |
| `CHAT_SERVICE_URL` | `http://localhost:8081` | `http://chat-service.fmc-app.svc.cluster.local:8081` |
| `FMC_DATA_URL` | `http://localhost:8082` | `http://fmc-data.fmc-app.svc.cluster.local:8082` |
| `CHAT_STREAM_RESPONSE_TIMEOUT_MS` | `180000` | 같음 |
| `CHAT_RESPONSE_TIMEOUT_MS` | `10000` | 같음 |
| `FMC_RESPONSE_TIMEOUT_MS` | `5000` | 같음 |
| `GATEWAY_CONNECT_TIMEOUT_MS` | `2000` | 같음 |
| `GATEWAY_RESPONSE_TIMEOUT` | `10s` | 같음(라우트 밖 전역값) |
| `CORS_ALLOWED_ORIGINS` | `http://localhost:5183` | 같은 출처라 쓰이지 않음 |
| `LOG_FORMAT` · `LOG_LEVEL` · `LOG_LEVEL_APP` | `ecs` · `INFO` · `INFO` | 같음 |
| `SHUTDOWN_TIMEOUT` | `20s` | 같음 |

비밀 값 없음.

## 4. 헬스·로그

- `/actuator/health`, `/actuator/health/liveness`, `/actuator/health/readiness` (K8s 프로브). 설계서 §3 #10대로 Spring 서비스는 `/healthz` 대신 actuator를 쓴다.
- 로그: ECS JSON 한 줄, 필드 `requestId`. 접근 로그(`com.fmc.gateway.access`)에 `http_method`·`url_path`·`http_status`·`duration_ms`·`route_id`.

## 5. 실행

```bash
./gradlew test bootJar              # 테스트 + build/libs/api-gateway-0.1.0.jar
java -jar build/libs/api-gateway-0.1.0.jar
docker build -t fmc/api-gateway:0.1.0 .   # 이미지 빌드·적재는 W1-P6
```
