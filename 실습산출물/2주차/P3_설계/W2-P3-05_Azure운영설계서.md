# W2-P3-05 Azure 운영설계서 — FMC DEV 배포

| 항목 | 내용 |
|---|---|
| 문서 ID | W2-P3-05 (사용자 추가 요청 — 과제 18개 밖, 2주차 P3 단계의 다음 번호. 리테일 `실습산출물/2주차/P3_설계/W2-P3-05_Azure마이그레이션설계서.md`를 FMC 서비스 기준으로 변환) |
| 주차·단계 | 2주차 · P3 설계 |
| 작성일 | 2026-11-28 |
| 입력(근거) | ①정본: [ADR-201](../../../../산출물/sdd/01_planning/03_architecture/ADR-201-fmc-local-first-container-apps.md)(로컬 우선·Container Apps DEV) · [fmc_architecture.md](../../../../산출물/sdd/01_planning/03_architecture/fmc_architecture.md) §2 FC-01~14·§4 배치표 · [fmc_nonfunctional.md](../../../../산출물/sdd/01_planning/08_nonfunctional/fmc_nonfunctional.md) ②이번 주 FMC 설계: [W2-P3-01](W2-P3-01_파이프라인설계서.md)·[W2-P3-02](W2-P3-02_RAG인덱스설계서.md)(그래프 PG 표 결정)·[W2-P3-03](W2-P3-03_LLM연동설계서.md)(LiteLLM·Redis 캐시 계획) ③리테일 원본(읽기만, J-6): `실습산출물/2주차/P3_설계/W2-P3-05_Azure마이그레이션설계서.md`와 그 검증 문서 — Azure 플랫폼 사실(관리 ID 선택 기준, AI Search 한도, ACA 한도 등)만 가져오고 리테일 전용 결정(인덱스 상세 필드명 등)은 가져오지 않았다 ④로컬 실측: `app/platform/k8s/base/*.yaml`(PG·ES·Qdrant 리소스 요청) ⑤Azure 공식 가격: Azure Retail Prices API(`prices.azure.com`, `armRegionName=koreacentral`, 2026-11-28 조회) — §8 |
| 상태 | 초안 — 설계만 한다. Azure 리소스를 만들지 않았고 비용이 드는 명령은 실행하지 않았다(R-2). 메인 세션(1주차 담당)의 위임 작업(2026-11-28) |

> 경로는 산출물 루트 `jang_retail-chatbot/실습산출물/2주차/` 기준이다. **이 문서는 정본이 아니다**(J-1) — 컴퓨트 선택(ACA vs AKS vs App Service)·FC 구성요소 정의·NFR 수치는 이미 정본([ADR-201](../../../../산출물/sdd/01_planning/03_architecture/ADR-201-fmc-local-first-container-apps.md), [fmc_architecture.md](../../../../산출물/sdd/01_planning/03_architecture/fmc_architecture.md))에 있으므로 다시 쓰지 않고 링크한다. 이 문서는 정본이 **아직 정하지 않은 것**(리소스 이름·SKU·개수·비용, ID 매트릭스, 저장소 대응의 세부, 배포 경로의 단계별 순서, 로컬과의 차이·미검증 항목)만 채운다.

## 0. 요약

1. **컴퓨트는 이미 결정됨**(ADR-201) — Container Apps 1개 환경, DEV만. 이 문서는 그 위에 리소스 이름·SKU·개수·비용을 얹는다.
2. **저장소 3종을 FMC는 리테일보다 적게 옮긴다**: PostgreSQL → **Azure Database for PostgreSQL 유연 서버**(bronze·ops·+silver·gold, 그리고 이번 주 설계한 `graph.node`/`graph.edge` 포함 — 새 확장 없이 그대로 복제), Elasticsearch+Qdrant → **당분간 컨테이너 유지**(fmc_architecture.md §4의 기존 결정과 일치 — "비용 비교 후 AI Search 검토"), 그래프는 **Neo4j·Apache AGE 둘 다 쓰지 않으므로 이전 대상이 0개**(W2-P3-02 §9의 사용자 결정 — 같은 PostgreSQL 표라 리테일의 §8 AGE 포팅 작업 전체가 FMC에는 없음).
3. **LLM은 로컬 Ollama(exaone3.5, NC 라이선스라 운영 불가) → Azure OpenAI**. 서비스는 별칭(`chat-small`·`chat-large`·`embed`)만 안다(ADR-001, FC-13). LiteLLM을 ACA 앱으로 그대로 올려 앱 코드 변경 0.
4. **적재는 ACA Job**(FC-10, fmc-tracer를 그대로) — Airflow 등 오케스트레이터를 계획하지 않으므로 리테일의 "Airflow 매니지드 없음" 문제 자체가 FMC에는 없다.
5. **실시간성이 리테일과 다른 제약**: FMC는 장비 8대의 수집 끊김을 **15초 안에 반영**해야 한다(FMC-NFR-07). ACA의 요청 제한 240초는 문제없지만, 최소 복제 0(scale-to-zero)은 **첫 heartbeat 판정이 15초를 넘길 수 있어 FC-09(fmc-data)·FC-11(fmc-simulator/fmc-live)는 최소 복제 1 고정**이 필요하다 — ADR-201 "결과" 절의 "발표 시간에는 최소 복제 1"보다 더 넓게, **상시** 최소 1로 둔다.
6. **ID 설계는 방향별**(앱→데이터는 서비스별 UAMI, 플랫폼→플랫폼은 SAMI) — 원칙은 Azure 공식 권고(§6 출처)이고 리테일과 같지만, FMC는 서비스 9개 기준으로 다시 매트릭스를 짰다.
7. **비용은 Azure Retail Prices API로 실측**(2026-11-28, Korea Central) — 가정이 아니라 조회값이다. 월 개략 **DEV 환경 USD 94~230**(≈ 13~33만 원, 2026-11-28 환율 참고용·LLM 토큰 사용량 제외). 범위가 넓은 이유: FC-09·11·검색 색인 컨테이너가 Container Apps에서 **Active**(0.01코어 초과 사용 또는 수신 1,000바이트/초 초과)로 과금되는지 **Idle**(그 미만, vCPU 단가 1/8)로 과금되는지를 실측하지 못했다 — §3·§8-3에 두 경우를 모두 적었다(R-4). 이 문서의 모든 비용 숫자는 §8-3 한 곳의 계산에서 나온다(§0·§3·§8이 서로 다른 숫자를 썼던 1차 초안 오류를 메인 세션 검토로 발견해 통일함, 2026-11-28 개정 1).
8. **확정 안 된 것 5건**을 §9에 모았다 — 검색 저장소 선택(컨테이너 vs AI Search), 모델 배포 유형, 인증 방식, SWA 사용 여부, AI Search로 갈 경우 한국어 분석기.

## 1. 정본 참조 — 중복해서 쓰지 않는다 (J-1·J-5)

| 주제 | 정본 위치 | 이 문서에서 하는 것 |
|---|---|---|
| 컴퓨트 선택(ACA, DEV만) | [ADR-201](../../../../산출물/sdd/01_planning/03_architecture/ADR-201-fmc-local-first-container-apps.md) | 재검토하지 않음. §3 리소스 목록·§6 배포 경로만 그 위에 추가 |
| 구성요소(FC-01~14)·배치표 | [fmc_architecture.md](../../../../산출물/sdd/01_planning/03_architecture/fmc_architecture.md) §2·§4 | §3에서 FC 번호로 참조, 이름·SKU만 새로 붙임 |
| NFR 수치 | [fmc_nonfunctional.md](../../../../산출물/sdd/01_planning/08_nonfunctional/fmc_nonfunctional.md) | §0-5·§5에서 영향만 씀 |
| fmc-data 분리 이유(Python) | [ADR-202](../../../../산출물/sdd/01_planning/03_architecture/ADR-202-fmc-python-data-service.md) | 링크만 |
| 판정은 코드(LLM 아님) | [ADR-203](../../../../산출물/sdd/01_planning/03_architecture/ADR-203-fmc-deterministic-judgement.md) | §4 FC-09 Azure OpenAI 역할이 "설명만"임을 밝힐 때 인용 |
| NL2SQL 쓰기 차단 | [ADR-204](../../../../산출물/sdd/01_planning/03_architecture/ADR-204-fmc-nl2sql-code-guard.md) | §4 PostgreSQL 역할 설계에 반영(`fmc_ro`) |
| 그래프 RAG = PG 표 2개(Neo4j·AGE 미사용) | [W2-P3-02](W2-P3-02_RAG인덱스설계서.md) §9 | §4·§9에서 "AGE 포팅 작업 없음"의 근거로 인용 |
| 모델 별칭·Redis 캐시 계획 | [W2-P3-03](W2-P3-03_LLM연동설계서.md) §1·§5 | §3·§4 Redis 리소스의 근거 |

## 2. 현재 로컬 구성 (2026-11-28 기준, 요약 — 전체는 정본 §2·§4)

```mermaid
flowchart LR
  U[운영자 브라우저] --> WEB[fmc-web Vue3]
  WEB --> GW[api-gateway]
  GW --> CHAT[chat-service]
  CHAT -->|SSE| AGT[fmc-agent LangGraph 라우터·진단·NL2SQL·FAQ]
  AGT --> DATA[fmc-data 경로·값 판정·알람·SQL창 API]
  AGT --> RET[retrieval-service 하이브리드 검색]
  AGT --> LLMGW[ai-gateway LiteLLM]
  CHAT --> LLMGW
  DATA --> PG[(PostgreSQL bronze·ops +graph)]
  RET --> ES[(Elasticsearch)]
  RET --> QD[(Qdrant)]
  RET --> PG
  RET --> LLMGW
  SIM[fmc-simulator 실시간 fmc-live, 장비 8대] --> TRACER[fmc-tracer 적재 Job]
  TRACER --> PG
  LLMGW --> OLL[호스트 Ollama exaone3.5 NC 라이선스·bge-m3]
```

| 구성요소(FC 번호) | 현재(로컬) | Azure에서 달라지는 점(요약 — 상세는 §3·§4) |
|---|---|---|
| FC-01 fmc-web | 호스트 프로세스(nginx 정적) | ACA 앱 또는 SWA(§9 D-4) |
| FC-02~09 (게이트웨이·채팅·에이전트 4종·검색·fmc-data) | 호스트 프로세스(k3d 미배치 — `dev-up.sh`) | ACA 앱, 로컬 k8s 리소스 요청 자체가 없어 **제안값**(§3 각주) |
| FC-10 fmc-tracer(적재 Job) | 호스트 프로세스 수동 실행 | ACA Job(예약 또는 수동) |
| FC-11 fmc-simulator(fmc-live) | 호스트 프로세스, 장비 8대 상시 송신 | ACA 앱, **최소 복제 1 고정**(NFR-07) |
| FC-12 PostgreSQL | k3d 컨테이너, requests cpu 100m·mem 512Mi / limits 1·1Gi, PVC 2Gi(`platform/k8s/base/postgresql.yaml`) | Azure Database for PostgreSQL 유연 서버 |
| FC-08 색인(ES·Qdrant) | k3d 컨테이너, ES requests 250m·1Gi/limits 2·1280Mi·PVC 2Gi, Qdrant requests 100m·256Mi/limits 1·512Mi·PVC 1Gi(같은 경로) | **컨테이너 유지**(ACA + Azure Files, fmc_architecture.md §4 기존 결정) |
| FC-13 ai-gateway(LiteLLM) | 호스트 프로세스 → 호스트 Ollama(exaone3.5·bge-m3) | ACA 앱 → Azure OpenAI |
| (계획) LLM 응답 캐시 | 미구현(W2-P3-03 설계만) | Azure Managed Redis |
| 그래프(`graph.node`·`graph.edge`) | FC-12 PostgreSQL 안의 표 2개(이번 주 신규 설계, 아직 DAG 미연결) | **이전 작업 없음** — 같은 PostgreSQL 유연 서버 안에 그대로(리테일의 Neo4j→AGE 포팅 같은 작업이 FMC에는 없음) |

## 3. 리소스 목록 (요청 1 — Azure 서비스 · 이름 규칙 · SKU · 개수 · 용도 · 환경별 · 월 개략 비용)

> 이름 규칙: `<리소스약어>-fmc-<env>`(예: `cae-fmc-dev` = Container Apps 환경). `env` ∈ `dev`(지금 설계 대상)·`stg`·`prod`(B-7 — 구성이 환경마다 다를 수 있음, 이 문서는 **dev만** 비용까지 설계하고 stg·prod는 구성 차이만 표시). SKU·단가는 §8 표(Azure Retail Prices API, 2026-11-28, koreacentral)를 그대로 인용한다.

| # | Azure 서비스 | 리소스 이름 | 개수 | 용도(FC 번호) | DEV SKU/크기 | STG/PROD 차이(B-7, 제안) | 월 개략 비용(DEV) |
|---|---|---|---|---|---|---|---|
| A-1 | Container Apps 환경 | `cae-fmc-dev` | 1 | FC-01~11·13을 담는 환경(workload profile: Consumption) | Consumption | 동일 구조, STG·PROD는 별도 환경(리소스 격리) | 환경 자체는 무료, 과금은 A-2 |
| A-2 | Container Apps(앱) | `ca-fmc-web-dev`·`ca-fmc-gw-dev`·`ca-fmc-chat-dev`·`ca-fmc-agent-dev`·`ca-fmc-retrieval-dev`·`ca-fmc-data-dev`·`ca-fmc-llmgw-dev` | 7(FC-01·02·03·04~07 합쳐 1개·08·09·13) | 무상태 앱 7개, 최소 복제 0(FC-09·11 제외, §0-5) | vCPU 0.5·메모리 1Gi **제안값**(로컬은 호스트 프로세스라 k8s 요청 없음 — §2 각주, 실측 전 반올림) | 동일 SKU, 복제 수만 환경별로(STG 2, PROD 2~3, 가용성 영역) | vCPU·메모리 사용량 비례(§8-1 산식). **월 free 180,000 vCPU-초·360,000 GiB-초·요청 2백만 건은 구독당 매달 무료**라 저사용 dev는 대부분 무료 구간 안 |
| A-3 | Container Apps(앱, 상시) | `ca-fmc-data-dev`·`ca-fmc-live-dev` | 2(FC-09·FC-11) | 실시간 판정 루프(5초 주기)·시뮬레이터(15초 주기), **최소 복제 1 고정**(NFR-07 15초) | vCPU 0.5·메모리 1Gi, min replica 1 | 동일, PROD는 2(가용성) | **Active/Idle 미확정**(§8-1 기준: vCPU 0.01코어 초과 또는 수신 1,000바이트/초 초과 = Active, 8배 비쌈) — **Active 가정 USD 77.76**(vCPU 62.21+메모리 15.55) / **Idle 가정 USD 23.33**(vCPU 7.78+메모리 15.55). 짧은 주기 작업이라 Idle에 가까울 수 있으나 **확인 필요**(R-4) — §8-3 |
| A-4 | Container Apps Job | `caj-fmc-ingest-dev` | 1(FC-10, fmc-tracer) | 적재(계약 검사→Bronze→heartbeat 판정), 트리거 실행만(idle 과금 없음) | vCPU 0.5·메모리 1Gi, 실행당 수 초~수십 초 | 동일, 트리거 주기만 환경별 | 실행 시간 비례, 매우 작음(월 USD 1 미만 추정) |
| A-5 | PostgreSQL 유연 서버 | `psql-fmc-dev` | 1 | FC-12: bronze·ops(+silver·gold)·`graph.node`/`graph.edge` | **Burstable B1ms**(1 vCPU, 2 GiB) | STG B2s, PROD General Purpose(가용성 영역) — 로컬 PG limits 1 vCPU·1Gi보다 여유 있게 | 컴퓨트 **USD 0.026/시간 ≈ USD 19**(§8-2) + 스토리지 32 GiB × USD 0.131/GiB ≈ **USD 4.2** + 백업 32 GiB × USD 0.095 ≈ **USD 3** = **약 USD 26** |
| A-6 | 검색 색인 컨테이너(결정 보류, §9 D-9) | `ca-fmc-es-dev`·`ca-fmc-qdrant-dev` | 2 | FC-08: Elasticsearch(BM25)·Qdrant(벡터) — fmc_architecture.md §4 기존 결정대로 컨테이너 유지 | ES vCPU 1·메모리 1.25Gi, Qdrant vCPU 0.5·메모리 0.5Gi(로컬 limits 그대로) + Azure Files 각 5Gi | 동일, PROD는 메모리만 상향(색인 증가분) | **1차 초안의 "USD 15~20"는 메모리 몫만 계산한 오류(vCPU 몫 누락)였다 — 바로잡음**: **Active 가정 USD 106.92**(vCPU 93.31+메모리 13.61) / **Idle 가정 USD 25.27**(vCPU 11.66+메모리 13.61). ES·Qdrant는 색인·GC로 백그라운드 CPU를 계속 쓸 수 있어 fmc-data·fmc-live보다 Active에 가까울 가능성 — **확인 필요**(§8-3) |
| A-6' | (대안, 미채택) Azure AI Search | `srch-fmc-dev` | 0(설계만, §9 D-9) | A-6 대신 쓸 경우의 대안 — FMC는 아직 "컨테이너 유지" 결정이 살아 있어 **지금은 만들지 않는다** | Basic | S1 | Basic **USD 0.101/시간 ≈ USD 73**(§8-2) — A-6(컨테이너)보다 **더 비쌈**, 그래서 비용 비교 결론이 나올 때까지 보류 |
| A-7 | Container Registry | `acr-fmc-dev` | 1 | FC-14: 이미지 9개(앱 7·Job·시뮬레이터) 저장 | Basic(10 GiB 포함) | STG·PROD도 **같은 레지스트리 공유**(이미지 승격 — 재빌드 없음, 분석/20) | **USD 0.1666/일 ≈ USD 5**(§8-2) |
| A-8 | Storage(ADLS Gen2) | `stfmcdev` (컨테이너 `raw`) | 1 계정 | 원천 데이터(시뮬레이터 출력·문서 코퍼스 PDF·뉴스 JSONL) 불변 보관 | Hot LRS | 동일, PROD는 수명 주기 정책(Cool 전환) 추가 제안 | 2주차 코퍼스 실측 규모(원천 raw 약 2 GiB, §P2_분석 W2-P2-02) × **USD 0.02/GiB ≈ USD 0.04**(미미) |
| A-9 | Azure OpenAI(Foundry) | `aoai-fmc-dev` | 1 리소스, 배포 3개(`chat-small`·`chat-large`·`embed`) | FC-13 별칭 그대로 — 운영은 Azure OpenAI만(exaone3.5는 NC 라이선스라 §5 R-4와 같은 이유로 불가) | gpt-4o-mini급(Global Standard, 모델은 §9 D-2 골든셋 선정 전까지 임시) + text-embedding-3-large | 동일 배포, PROD는 TPM 한도 상향 | **토큰 사용량 비례**(§8-2) — 2주차 미니 세트 20문항 기준 추정 요청당 입력 약 1.5K·출력 0.3K 토큰 → 1,000회/월이면 **USD 1 미만**(cached 입력 단가로 하한선, §8-2 각주) |
| A-10 | Managed Redis | `redis-fmc-dev` | 1 | LLM 응답 캐시(W2-P3-03 §5 — embed·결정적 호출만) | **Balanced B0**(캐시 미사용 실패 시 캐시 없이 동작, §5 R-캐시) | STG·PROD는 B1 이상 + HA | **USD 0.019/시간 ≈ USD 13.7**(§8-2) |
| A-11 | Key Vault | `kv-fmc-dev` | 1 | 남는 비밀(외부 API 키 등)만 — 데이터 접근은 관리 ID | Standard | 환경별 분리(§4 ID 설계) | 작업당 USD 0.03/10,000 — 사실상 **USD 1 미만** |
| A-12 | Log Analytics + App Insights | `law-fmc-dev` | 1 | FC-01~13 관측(요청 ID·TTFT·판정 지연) | 종량(Pay-as-you-go) | 동일, 보존 기간만 환경별 | 데이터 수집 USD 3.11/GiB — 로그량 추정 전 **확인 필요**(§9) |
| A-13 | 배포 파이프라인 | GitHub Actions(저장소 내장) + `id-fmc-cicd`(UAMI+FIC) | - | FC-14 | - | - | GitHub Actions 무료 분(개인 계정) 안 — 과금 없음 |

**합계(DEV, 토큰 사용량 제외)**: **USD 94~230/월**(≈ 13~33만 원, 2026-11-28 환율 참고용) — A-3·A-6(상시 ACA 2종)의 Active/Idle 과금 여부가 범위의 거의 전부를 좌우한다(§8-1 기준 미확정, R-4). 계산 전 과정은 §8-3 한 곳에 모았다 — 이 문서 안에서 비용 숫자가 여러 곳에 흩어지지 않도록 §0·§3·§5·§8이 모두 같은 범위를 가리킨다.

## 4. 네트워크·보안 (요청 2)

### 4.1 공개 범위

| 경계 | 공개 여부 | 통제 |
|---|---|---|
| `ca-fmc-web-dev`(FC-01) | 공용 ingress(ACA 기본) — 유일한 **사람이 접근하는** 입구 | ACA 기본 인증(§9 D-5) 또는 게이트웨이단 JWT |
| `ca-fmc-gw-dev`(FC-02, api-gateway) | 웹이 호출하는 내부 ingress(공용 아님 — 운영자는 fmc-web을 거친다, 리테일처럼 API를 직접 공개하지 않음) | VNet 안에서만, mTLS는 ACA 환경 기본 |
| FC-03~09·13(채팅·에이전트·검색·fmc-data·LLM 게이트웨이) | 내부 ingress만 | VNet 안 서비스 간 호출 |
| PostgreSQL·Redis·Azure OpenAI·Key Vault | Private Endpoint(공용 접근 끔) | §4.2 |
| 색인 컨테이너(ES·Qdrant, A-6) | 내부 ingress만 | retrieval-service만 호출 |

### 4.2 관리 ID 매트릭스 (방향별 — 기준은 Microsoft 공식 권고, 출처 §10)

> 기준: 배포 전 역할 할당이 필요하거나(UAMI), 리소스 하나가 한 가지 일만 해서 삭제 시 권한도 같이 없어져야 하면(SAMI) 나눈다. FMC는 서비스 9개 기준으로 다시 짰다.

| ID | 종류 | 붙는 곳(FC) | 역할·범위 | 안 주는 것 |
|---|---|---|---|---|
| `id-acr-pull` | UAMI(공유) | 앱 7개·Job 1개 | AcrPull · `acr-fmc-dev` | 데이터 접근 전부 |
| `id-fmc-web` | UAMI | FC-01 | Key Vault Secrets User(남는 비밀만, 있을 때) | DB·LLM·검색 — 공용 입구가 뚫려도 데이터에 바로 안 닿음 |
| `id-fmc-gw` | UAMI | FC-02 | 없음(라우팅만) | — |
| `id-fmc-chat` | UAMI | FC-03 | PostgreSQL Entra 주체 → `chat_rw`(대화·메시지 표) | bronze·ops·graph 스키마 |
| `id-fmc-agent` | UAMI | FC-04~07 | PostgreSQL `fmc_ro`(읽기 전용, ADR-204와 같은 원칙 — **쓰기 역할 자체를 안 줌**), retrieval-service·fmc-data 호출(내부 호출이라 역할 불필요) | 쓰기 전부 |
| `id-fmc-retrieval` | UAMI | FC-08 | PostgreSQL `graph_ro`(`graph.node`/`graph.edge` 읽기), 색인 컨테이너는 내부 네트워크 접근(역할 불필요) — **AI Search로 가면**(§9 D-9) Search Index Data Reader 추가 | 인덱스 쓰기, 그래프 쓰기 |
| `id-fmc-data` | UAMI | FC-09 | PostgreSQL `fmc_ro` + `ops` 스키마 쓰기(판정 결과 적재는 FC-09 고유, W2-P3-01 §2.5) | — |
| `id-fmc-ingest` | UAMI | FC-10(Job) | Storage Blob Data Reader(`raw`), PostgreSQL `bronze_rw`·`graph_rw`(적재·그래프 갱신) | 앱 런타임 권한(잡에만 쓰기 권한을 모음, 리테일과 같은 원칙) |
| `id-fmc-llmgw` | UAMI | FC-13(LiteLLM) | Cognitive Services OpenAI User · `aoai-fmc-dev`, Redis 데이터 접근 정책(Object ID), Key Vault Secrets User(마스터 키) | 배포 생성·수정 |
| AI Search(§9 D-9로 갈 경우) | SAMI | — | Storage Blob Data Reader(통합 벡터화 쓸 때만) | 1차는 앱이 임베딩을 직접 만들어 보내므로 역할 0 |
| `id-fmc-cicd` | UAMI+FIC | GitHub Actions | AcrPush·배포 역할(dev 리소스 그룹) | prod 데이터 역할(지금은 prod 자체가 없음) |

- `fmc_ro`는 ADR-204의 "읽기 전용 역할"을 Entra 관리 ID로 그대로 잇는다 — 비밀번호 대신 토큰, 권한 범위는 동일.
- 역할 반영 지연(AI Search 5~10분 등, §9 D-9가 채택될 때만 해당)·토큰 캐시 약 24시간은 리테일 설계와 같은 Azure 공식 특성이라 재론하지 않는다(§10 출처).

### 4.3 비밀 보관(Key Vault)

| 항목 | 방식 |
|---|---|
| DB·검색·LLM·Redis 접속 | **관리 ID**(비밀 없음) — 로컬의 `.env`(R-3)는 Azure에서 토큰으로 대체 |
| 남는 비밀(외부 뉴스 API 키 등, W2-P2-02 수집기) | Key Vault 참조, ACA `identitySettings`로 UAMI 지정 |
| 전환 규칙 | 코드는 `DefaultAzureCredential`, 로컬은 환경 변수로 인증 방식을 고른다(로컬=비밀번호, Azure=Entra) — 실패 시 비밀번호로 자동 전환하는 분기는 **두지 않는다**(리테일 설계 §6.4 끝 문단과 같은 원칙) |

### 4.4 송수신 경로

```mermaid
flowchart LR
  USER[운영자] -->|HTTPS| WEB[ca-fmc-web-dev 공용]
  WEB -->|VNet 내부| GW[ca-fmc-gw-dev]
  GW --> CHAT[ca-fmc-chat-dev]
  CHAT -->|SSE| AGENT[ca-fmc-agent-dev]
  AGENT --> DATA[ca-fmc-data-dev]
  AGENT --> RET[ca-fmc-retrieval-dev]
  AGENT --> LLMGW[ca-fmc-llmgw-dev]
  CHAT --> LLMGW
  DATA -->|Private Endpoint| PSQL[(psql-fmc-dev)]
  RET -->|Private Endpoint| PSQL
  RET --> ESQD[ca-fmc-es-dev / ca-fmc-qdrant-dev 내부]
  LLMGW -->|Private Endpoint| AOAI[aoai-fmc-dev]
  LLMGW -->|Private Endpoint| REDIS[redis-fmc-dev]
  JOB[caj-fmc-ingest-dev] -->|Private Endpoint| BLOB[(stfmcdev/raw)]
  JOB --> PSQL
  SIM[ca-fmc-live-dev] --> JOB
```

## 5. 데이터 저장소 대응표 (요청 3)

| 로컬(k3d) | Azure | 비고 |
|---|---|---|
| PostgreSQL 컨테이너(bronze·ops, PVC 2Gi) | **Azure Database for PostgreSQL 유연 서버**(A-5) | Flyway 그대로, 접속 정보만 Entra 토큰으로. `graph.node`/`graph.edge`도 같은 서버 안(§0-2) |
| Elasticsearch 컨테이너(BM25, PVC 2Gi) | **컨테이너 유지**(A-6, ACA + Azure Files) — **대안**: Azure AI Search(A-6', §9 D-9) | fmc_architecture.md §4 기존 결정("비용 비교 후 AI Search 검토")을 그대로 따른다. §3·§8-3에서 실측 단가로 비교하니 AI Search Basic(USD 73)이 컨테이너의 **Active 가정(USD 106.92)보다는 싸고 Idle 가정(USD 25.27)보다는 비쌈** — Active/Idle이 확정돼야 결론이 난다(§9 D-10). 지금은 컨테이너 유지를 잠정 권고하되, 실측 전까지는 AI Search가 더 쌀 가능성도 열어 둔다 |
| Qdrant 컨테이너(벡터, PVC 1Gi) | **컨테이너 유지**(A-6) | 위와 같음 |
| 그래프(`graph.node`·`graph.edge`, FC-12 PostgreSQL 안) | **이전 없음** — 같은 PostgreSQL 유연 서버 | 리테일의 "Neo4j→Apache AGE 포팅"(8.2 문법 변경 8건) 같은 작업이 FMC에는 **없다**. 사용자가 이미 "PostgreSQL 최소화" 방향으로 결정했기 때문(W2-P3-02 §9) |
| 원천 데이터(`app/data/raw` — 시뮬레이터 출력·문서 코퍼스·뉴스) | **Storage Blob(ADLS Gen2)** `raw` 컨테이너, 불변 | W2-P2-02 실측 규모(36 런·63 문서·45 뉴스) 기준 raw 약 2 GiB |
| LiteLLM → 호스트 Ollama(exaone3.5·bge-m3) | **LiteLLM(ACA 앱) → Azure OpenAI** | 서비스는 별칭만 앎(ADR-001), 모델 선정은 §9 D-2 |
| (계획) LLM 응답 캐시 | **Azure Managed Redis**(A-10) | W2-P3-03 §5 캐시 규칙 그대로 — embed·결정적 호출만 |
| Secret 3개(`.env`) | **Key Vault + 관리 ID** | §4.3 |

## 6. 배포 경로 (요청 4)

```mermaid
flowchart LR
  DEV[개발자 push] --> GHA[GitHub Actions]
  GHA -->|OIDC, id-fmc-cicd| ACR[acr-fmc-dev 이미지 push]
  ACR --> DEPLOY[ACA revision 배포]
  DEPLOY --> VERIFY[verify_dev 스모크]
  VERIFY -->|실패| ROLLBACK[직전 리비전으로 트래픽 복귀]
  VERIFY -->|성공| LIVE[신규 리비전 100%]
```

| 단계 | 내용 | 근거 |
|---|---|---|
| 1. 빌드 | GitHub Actions가 서비스 9개 이미지를 `linux/amd64`로 빌드(로컬은 arm64라 §9 R-7과 같은 주의 — 1주차부터 이미 amd64/arm64 멀티 빌드 문제가 있었음, `build-all.sh`) | ADR-201 "GitHub Actions(OIDC)로 배포" |
| 2. 인증 | `id-fmc-cicd`(UAMI+FIC, subject `repo:<org/repo>:environment:dev`) — 저장소 비밀에 서비스 주체 키를 두지 않음(R-3) | §4.2 |
| 3. 푸시 | ACR(`acr-fmc-dev`)로 push, 같은 이미지를 dev에만 배포(아직 stg·prod 없음 — B-7 "환경마다 구성이 다를 수 있다"를 전제로 오버레이는 Bicep 파라미터 파일로 미리 분리) | 분석/20 "같은 이미지 승격" |
| 4. 배포 | ACA 리비전 생성, 트래픽 100% 즉시 전환(1인 개발 단계라 카나리 없음 — 팀 작업으로 커지면 가중치 전환 재검토, §9) | ADR-201 |
| 5. 검증 | `verify_dev`(산출물/CLAUDE.md §2 "완료 판정" 원칙과 동일하게, FMC도 배포 직후 `/smoke <dev-url>` 격) — S1~S4 미니 세트(W2-P1-01 하네스, `quick_eval.py`)를 Azure dev 엔드포인트로 재실행하는 것을 제안 | FMC-F009-AC2 |
| 6. 실패 시 롤백 | 검증 실패 → 직전 리비전으로 트래픽 복귀(ACA 리비전 트래픽 가중치) | ADR-201 "실패하면 직전 리비전으로 되돌린다" |
| 7. 발표 후 정리 | `azd down` — URL이 내려가도 되도록 캡처를 먼저 남긴다 | ADR-201 "결과" |

## 7. 로컬과 다른 점 · 제약 · 미검증 항목 (요청 5)

| # | 차이·제약 | 영향 | 비고 |
|---|---|---|---|
| C-1 | 로컬 앱 서비스(FC-01~09·13)는 **호스트 프로세스**이고 k8s 리소스 요청이 없다 | §3 ACA vCPU·메모리는 **실측값이 아니라 제안값** | 실제 배포 시 1차 운영 데이터로 재산정 필요 |
| C-2 | ACA 요청 제한 240초, SSE 응답은 지금 최대 약 60~120초(FMC-NFR-01 p95 ≤15초 목표와는 별개로 측정된 전체 분포, W2-P1-01) | 당장은 여유 있음 | 문항이 늘면 재확인 |
| C-3 | exaone3.5 **NC(비상업) 라이선스** | 운영(Azure)에서 쓸 수 없음 — 로컬 개발·비교 전용 | 리테일과 같은 제약(R-4) |
| C-4 | FMC는 실시간 스트림(fmc-live, 장비 8대 상시 송신)이 있어 **scale-to-zero를 못 쓰는 서비스가 리테일보다 많다**(FC-09·FC-11 상시 1) | DEV 비용이 리테일보다 "항상 켜진 몫"이 더 큼(§3 A-3가 최대 비용 항목) | ADR-201 "최소 복제 0이면 느리다"를 FMC는 더 엄격하게 적용(판정 지연 NFR-07) |
| C-5 | 그래프(`graph.node`/`graph.edge`)는 **DAG에 아직 연결 안 됨**(W2-P3-01 §9 — extract_entities 프롬프트만 있고 실행 안 함) | Azure 이전 시점에도 그래프 데이터가 비어 있을 수 있음 | 실행은 P4 이후(개발 단계)에서 |
| C-6 | **실제 Azure에 띄워 본 적 없음** — ACA 240초·SSE 버퍼링·역할 반영 지연 등은 모두 Azure 공식 문서 기준(§10), 실측 아님 | 배포 1단계에서 재확인 필요 | R-2(로컬·비용 0) 때문에 이 세션에서는 배포하지 않음 |
| C-7 | 비용(§8)은 **Azure Retail Prices API 조회값**이지 실제 청구서가 아니다. 토큰 사용량·실제 트래픽에 따라 달라짐 | §8-3 "확인 못 한 것" 참고 | 1단계 배포 후 Cost Management로 재확인 |

## 8. 비용 — 근거 표 (R-4, Azure Retail Prices API 실측, 2026-11-28 조회, `armRegionName=koreacentral`)

> **방법**: `https://prices.azure.com/api/retail/prices?$filter=armRegionName eq 'koreacentral' and ...`를 직접 호출해 JSON 응답의 `unitPrice`를 그대로 인용했다(가격 페이지는 자바스크립트로 렌더링돼 열람만으로는 숫자가 안 보여 공식 API로 재확인). 이 세션에서 Azure 리소스를 만들지는 않았다(R-2) — 조회만 했다.

### 8-1. Container Apps 단가(실측)

| 항목 | 단가 | 비고 |
|---|---|---|
| Standard vCPU Active | USD 0.000024/초 | 활성 복제 — **공식 기준**: 복제의 vCPU 사용률이 0.01코어를 넘거나 수신 데이터가 1,000바이트/초를 넘으면 Active(§10 출처) |
| Standard vCPU Idle | USD 0.000003/초 | 유휴 복제(위 기준 미만) — Active의 **1/8** 단가 |
| Standard Memory(Active/Idle 동일) | USD 0.000003/GiB·초 | 메모리는 Active·Idle 구분 없이 같은 단가 |
| Standard Requests | USD 0.40/백만 건 | |
| 월 무료 할당(구독당) | vCPU 180,000초 + 메모리 360,000 GiB·초 + 요청 2,000,000건 | **구독 전체 공유**(앱별 아님). FC-09·11·FC-08 색인(A-3·A-6, 상시 vCPU 2.5개 합계)은 한 달에 vCPU 약 648만 초를 써 이 할당을 훨씬 넘는다 — 무료 구간은 사실상 A-2(scale-to-zero, 트래픽 적은 앱 7개)에만 의미 있다 |
| **실제 적용(미확정)** | FC-09(5초 주기 판정 루프)·FC-11(15초 주기 시뮬레이터)·ES·Qdrant는 호출 대기가 아니라 **백그라운드 작업**이라 위 공식 기준의 "0.01코어 초과" 여부가 Active·Idle을 가른다 | 이 세션에서 실측하지 못함 — §8-3에 두 경우 모두 계산(R-4) |

### 8-2. 그 외 리소스 단가(실측)

| 리소스 | SKU | 단가 | 월 환산(개략) |
|---|---|---|---|
| PostgreSQL 유연 서버 컴퓨트 | Burstable B1MS | USD 0.026/시간 | ≈ USD 19 |
| PostgreSQL 유연 서버 컴퓨트(대안) | Burstable B2S | USD 0.104/시간 | ≈ USD 76 |
| PostgreSQL 스토리지 | Premium SSD v2 | USD 0.131/GiB·월 | 32 GiB ≈ USD 4.2 |
| PostgreSQL 백업 스토리지 | Backup Storage LRS | USD 0.095/GiB·월 | 32 GiB ≈ USD 3.0 |
| Container Registry | Basic(10 GiB 포함) | USD 0.1666/일 | ≈ USD 5.0 |
| Container Registry | Standard(100 GiB 포함) | USD 0.6666/일 | ≈ USD 20.0 |
| Blob Storage | General Block Blob v2, Hot LRS | USD 0.0192/GiB·월 | 2 GiB ≈ USD 0.04 |
| Azure AI Search(대안, §9 D-9) | Basic | USD 0.101/시간 | ≈ USD 73 |
| Azure AI Search(대안) | Standard S1 | USD 0.336/시간 | ≈ USD 242 |
| Azure Managed Redis | Balanced B0 | USD 0.019/시간 | ≈ USD 13.7 |
| Key Vault | Standard, 작업 | USD 0.03/1만 건 | 사실상 무시 가능 |
| Log Analytics | Analytics Logs 수집 | USD 3.11/GiB | 로그량 추정 전 **확인 필요** |
| Azure OpenAI 임베딩 | `text-embedding-3-large`(Data Zone) | USD 0.000156/1K 토큰(≈ USD 0.156/백만) | 재색인 3,000청크 기준 1회 약 USD 0.3 미만 |
| Azure OpenAI 채팅(참고치) | `gpt-4o-mini-0718` 캐시드 입력(global) | USD 0.000075/1K 토큰 | **정식(비캐시) 입력·출력 단가는 이 조회에서 정확한 meterName을 못 찾음 — 확인 필요**(§9). 같은 세대 캐시드 입력이 이 값이라는 것만 확인됨 |

### 8-3. 월 합계 추정(DEV, 토큰·로그 사용량 제외) — **이 문서의 비용 숫자는 모두 여기서 나온다**

> **개정 1(2026-11-28)**: 메인 세션 검토로 두 가지 오류를 발견해 바로잡았다 — ①A-3·A-6의 vCPU를 **Active 단가로만** 계산해 Idle(1/8 단가)과의 차이를 반영하지 못했다 ②A-6의 "USD 15~20"는 **메모리 몫만** 계산하고 vCPU 몫을 빠뜨린 값이었다. 아래는 vCPU·메모리를 모두 포함해 Active 가정·Idle 가정 둘 다 다시 계산한 것이다.

```text
[고정 비용 — Active/Idle과 무관]
A-5 PostgreSQL(B1ms 컴퓨트 18.72 + 스토리지 4.19 + 백업 3.04)   = USD 25.95
A-7 Container Registry(Basic)                                    = USD 5.00
A-10 Managed Redis(Balanced B0)                                   = USD 13.68
A-8 Blob·A-11 Key Vault(미미)                                     = USD 0.50
                                                      고정 소계    = USD 45.13

[A-3: FC-09·FC-11, 각 vCPU 0.5·메모리 1Gi, 2개 합산]
  vCPU  — Active: 0.000024 × 1.0 × 2,592,000초 = USD 62.21 / Idle: 0.000003 × 1.0 × 2,592,000초 = USD 7.78
  메모리 — (Active=Idle 동일) 0.000003 × 2.0GiB × 2,592,000초 = USD 15.55
  A-3 합계 — Active 가정 USD 77.76 / Idle 가정 USD 23.33

[A-6: ES(vCPU 1·메모리 1.25Gi) + Qdrant(vCPU 0.5·메모리 0.5Gi)]
  vCPU  — Active: 0.000024 × 1.5 × 2,592,000초 = USD 93.31 / Idle: 0.000003 × 1.5 × 2,592,000초 = USD 11.66
  메모리 — 0.000003 × 1.75GiB × 2,592,000초 = USD 13.61
  A-6 합계 — Active 가정 USD 106.92 / Idle 가정 USD 25.27

─────────────────────────────────────────────────────────────
Idle 가정 총합   = 45.13 + 23.33 + 25.27  = USD 93.73/월   (≈ 13.6만 원)
Active 가정 총합 = 45.13 + 77.76 + 106.92 = USD 229.81/월  (≈ 33.3만 원)
```

**결론·권고**: 월 비용은 **USD 94~230**(≈ 13~33만 원, 2026-11-28 환율 참고용·FX 미확정)로 쓴다 — §0·§3·§5가 모두 이 범위를 가리키도록 통일했다. 범위가 넓은 이유는 FC-09·FC-11(짧은 주기 백그라운드 작업)과 ES·Qdrant(색인·GC로 지속 CPU를 쓸 수 있음)가 ACA의 Active/Idle 판정 기준(§8-1 "0.01코어 초과")에서 어느 쪽에 드는지 **이 세션에서 실측하지 못했기 때문**이다(R-4) — §9 D-10에 결정 항목으로 남긴다. 무료 할당(월 vCPU 180,000초)은 A-3·A-6의 상시 사용량(약 648만 vCPU·초/월)에 비하면 미미해 위 계산에서 무시했다(§8-1 각주) — A-2(scale-to-zero 앱 7개)는 트래픽이 적은 dev 단계에서 대부분 무료 구간 안에 들어올 것으로 가정했다(실측 전 가정).

### 확인하지 못한 것 (R-4)

Global Standard 배포의 데이터 처리 위치, `gpt-4o-mini`(또는 §9 D-2에서 최종 선정할 모델)의 정식 입력·출력 단가(이 조회에서 meterName을 특정하지 못함), Log Analytics 실제 로그량, Static Web Apps 요금(이 지역 조회에서 결과 0건 — 사용 여부가 §9 D-4 미정이라 조회 범위에서 제외), 실제 트래픽 기준 요청 수·토큰 사용량(1단계 배포 전에는 추정만 가능), ES·Qdrant를 ACA에서 영구 볼륨(Azure Files)으로 운영할 때의 IOPS 요금.

## 9. 결정 필요 (팀·강사 확인)

| ID | 결정할 것 | 이 문서의 제안 |
|---|---|---|
| D-1 | FC-01(fmc-web) 배치: ACA vs Static Web Apps | 화면이 단순(정적 Vue3)하므로 SWA가 비용·배포 면에서 유리 — 다만 1차는 ACA로 통일(리테일처럼 백엔드 FQDN 직접 호출 패턴을 그대로 가져올 수 있어 변경 적음). 팀 결정 필요 |
| D-2 | `chat-small`·`chat-large`·`embed` 실제 Azure OpenAI 모델 | 골든셋(W2-P3-04)으로 후보 비교 후 선정 — 이 문서의 `gpt-4o-mini`급은 비용 산정용 임시값 |
| D-3 | 사용자 인증 방식(ACA 기본 인증 vs 게이트웨이 JWT) | 운영자 단일 역할(FMC README 기준 "mode는 operator 하나")이면 ACA 기본 인증으로 충분 — 역할 구분이 필요해지면 JWT |
| D-4 | fmc-web을 SWA로 옮길지 | D-1과 연동, 보류 |
| D-5 | STG·PROD 리소스 그룹·네트워크 분리 시점 | 지금은 DEV만 설계 — 산출물/CLAUDE.md의 "운영은 정본 SDD 흐름"과 별개로, FMC README 기준 DEV만 1차 배포 목표이므로 이번 설계는 DEV로 한정 |
| D-6 | 로그 보존 기간·Log Analytics 예상 수집량 | 1단계 배포 후 1주일 실측하여 §8-3을 갱신 |
| D-7 | ACA 최소 복제 1 고정 대상을 FC-09·11로 한정할지, FC-13(LLM 게이트웨이)도 포함할지 | 응답 지연이 FMC-NFR-01(첫 토큰 p95 ≤3초)에 영향을 주므로 LLM 게이트웨이도 최소 복제 1을 권고 — 비용 영향(§8-3) 재계산 필요 |
| D-8 | GitHub Actions 배포를 PR 기반으로 바꿀 시점 | 산출물/jang_retail-chatbot/CLAUDE.md B-3 "지금은 1인 진행이라 PR 생략, dev 직접 커밋" 원칙과 같게, **Azure 배포도 당분간 push 즉시 반영** — 팀 작업으로 커지면 PR 승인 게이트 추가 |
| D-9 | FC-08 색인: 컨테이너 유지 vs Azure AI Search 전환 | **잠정 컨테이너 유지**(§5) — AI Search Basic(USD 73)이 컨테이너의 Idle 가정(USD 25.27)보다는 비싸고 Active 가정(USD 106.92)보다는 싸다. **D-10(Active/Idle 실측)이 끝나야 확정** — 지금은 fmc_architecture.md §4의 "검토" 문구를 바꾸지 않는다(정본 수정은 실측 후 메인 세션과 협의 — J-1) |
| D-10 | FC-09·FC-11·FC-08 색인 컨테이너가 ACA에서 Active로 과금되는지 Idle로 과금되는지(§8-1 "0.01코어 초과" 기준) | **실측 필요** — 1단계 배포 후 Azure Monitor 지표(`UsageNanoCores` 또는 청구서의 vCPU Active/Idle 사용량 분해)로 확인. 그 전까지 §8-3의 USD 94~230 범위를 그대로 쓴다 |

## 10. 근거 — Azure 공식 문서·API (2026-11-28 조회)

| 사실 | 출처 |
|---|---|
| Container Apps 과금 구조(vCPU·메모리 초당, 무료 할당 180,000 vCPU-초·360,000 GiB-초·요청 2백만 건), Active/Idle 요율 | https://learn.microsoft.com/en-us/azure/container-apps/billing · https://azure.microsoft.com/en-us/pricing/details/container-apps/ |
| ACA 요청 제한 240초, Premium ingress | https://learn.microsoft.com/en-us/azure/container-apps/ingress-overview |
| PostgreSQL 유연 서버 Burstable B1ms·B2s 단가, 스토리지·백업 단가 | https://azure.microsoft.com/en-us/pricing/details/postgresql/flexible-server/ (Azure Retail Prices API 직접 조회로 재확인, armRegionName=koreacentral) |
| Container Registry Basic·Standard 단가·포함 용량 | https://learn.microsoft.com/en-us/azure/container-registry/container-registry-skus · Retail Prices API |
| Blob Storage Hot LRS 단가(General Block Blob v2) | https://azure.microsoft.com/en-us/pricing/details/storage/blobs/ · Retail Prices API |
| Azure AI Search Basic·S1 단가, 지역(Korea Central) | https://learn.microsoft.com/en-us/azure/search/search-region-support · Retail Prices API |
| Azure Managed Redis Balanced 티어 단가 | https://learn.microsoft.com/en-us/azure/redis/overview · Retail Prices API |
| Azure OpenAI 임베딩(`text-embedding-3-large`)·채팅 모델 단가 | https://azure.microsoft.com/en-us/pricing/details/cognitive-services/openai-service/ · Retail Prices API |
| Key Vault 작업 단가, Log Analytics 수집 단가 | Retail Prices API |
| 관리 ID 시스템·사용자 할당 선택 기준 | https://learn.microsoft.com/en-us/entra/identity/managed-identities-azure-resources/managed-identity-best-practice-recommendations |
| ACA 관리 ID(시스템·사용자 할당), Key Vault 참조 | https://learn.microsoft.com/en-us/azure/container-apps/managed-identity · https://learn.microsoft.com/en-us/azure/container-apps/manage-secrets |
| PostgreSQL 유연 서버 관리 ID 접속 | https://learn.microsoft.com/en-us/azure/postgresql/security/security-connect-with-managed-identity |
| Azure OpenAI 역할(OpenAI User) | https://learn.microsoft.com/en-us/azure/foundry-classic/openai/how-to/role-based-access-control |
| Azure Managed Redis Entra 인증 | https://learn.microsoft.com/en-us/azure/redis/entra-for-authentication |
| GitHub Actions OIDC(UAMI FIC) | https://learn.microsoft.com/en-us/azure/developer/github/connect-from-azure-openid-connect |
| Azure Retail Prices API 사용법 | https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices |

**확인하지 못한 것**: §8-3 "확인하지 못한 것" 참고.
