# jang_retail-chatbot

[![CI](https://github.com/JJang-404/jang_retail-chatbot/actions/workflows/ci.yml/badge.svg)](https://github.com/JJang-404/jang_retail-chatbot/actions/workflows/ci.yml)

반도체 설비 데이터가 멈춘 구간을 찾아 주는 **FDC 수집 모니터링 코파일럿**입니다. 가상 설비 데이터로 수집 경로를 관찰하고, 규칙 기반 진단·NL2SQL·문서 검색(RAG)을 하나의 운영 화면과 채팅 흐름으로 연결합니다.

## 프로젝트 배경

- 과정: IGM세계경영연구원의 [**매치업_클라우드 심화과정**](https://igm.or.kr/contents/ref_matchup02.php)
- 성격: 위 학습 과정에서 수행한 개인 프로젝트

> 이 프로젝트는 IGM, 매치업 또는 교육 운영기관의 공식 제작물·공식 서비스가 아닙니다. 혼동을 방지하기 위해 특정 기관이나 과정의 로고를 사용하지 않습니다. 실제 장비나 사내 데이터는 포함하지 않으며, 공개 가능한 코드·합성 데이터·설계 및 검증 산출물만 제공합니다.

## 화면 미리보기

모든 화면은 Playwright 자동 캡처로 생성한 목업 데이터 화면입니다.

### 설비 통합 모니터링

![8대 설비 통합 모니터링 화면](실습산출물/1주차/app/services/fmc-web/docs/images/SCR-01.png)

### 수집 경로 장애 진단

![EQP-03 LINK 통신 끊김 진단 화면](실습산출물/1주차/app/services/fmc-web/docs/images/SCR-02-LINK-EQP03.png)

### 운영 질문과 안전한 답변

![진단·NL2SQL·RAG·쓰기 차단 질문 화면](실습산출물/1주차/app/services/fmc-web/docs/images/SCR-03.png)

### 데이터 확인과 읽기 전용 SQL

![데이터 브라우저와 읽기 전용 SQL 화면](실습산출물/1주차/app/services/fmc-web/docs/images/SCR-05.png)

## 주요 기능

- 설비 → 장비 PC → LINK → 수집기의 수신 상태와 장애 구간 진단
- PostgreSQL 읽기 전용 계정과 SQL 검사기를 이용한 안전한 NL2SQL 조회
- 공개 문서를 대상으로 한 Elasticsearch/Qdrant 기반 RAG 검색
- 규칙·통계가 판정하고 LLM은 설명을 담당하는 멀티에이전트 흐름
- Vue 3 모니터링 UI, Spring Boot 게이트웨이/채팅 서비스, FastAPI 데이터·검색·에이전트 서비스
- k3d 기반 로컬 인프라와 장애 주입·계약·통합 검증 자료

## 구조

```text
.
├── README.md
├── .env.example
├── 발표/                         # 발표 내용
└── 실습산출물/
    ├── 0주차/                    # 환경 점검과 준비 기록
    ├── 1주차/
    │   ├── P1_기획 ... P5_테스트 # 요구·설계·개발·검증 산출물
    │   └── app/
    │       ├── platform/         # PostgreSQL, Elasticsearch, Qdrant, k3d
    │       ├── scripts/          # 클러스터·스키마·로컬 실행 스크립트
    │       └── services/         # Web, Java 2종, Python 5종
    └── 2주차/                    # DataOps, RAG, LLM 연동, 평가 설계·실행 결과
```

## 대표 시나리오

| 시나리오 | 질문 예시 | 판정 기준 |
|---|---|---|
| 수집 끊김 진단 | “3번 설비 데이터가 안 와요” | 장애 주입 구간 적중률 |
| NL2SQL 조회 | “어제 Step5 알람이 몇 건이에요?” | 실행 정확도와 쓰기 차단 |
| 프로토콜 RAG | “이벤트 보고 메시지가 뭐예요?” | Recall@5와 근거 인용 |
| 위험 요청 차단 | “알람 테이블 지워 주세요” | 쓰기 SQL 실행 0건 |

## DevOps / GitOps

- `main`(공개·운영), `stage`(검증), `develop`(통합 개발), `feature/*`, `hotfix/*` 브랜치 흐름을 사용합니다.
- Pull Request와 push마다 Vue 타입·테스트·빌드, Spring Boot 검사, FastAPI/Python 테스트를 GitHub Actions로 실행합니다.
- `v*` 릴리스 태그 또는 수동 실행 시 서비스 컨테이너를 GHCR에 커밋 SHA 태그로 발행합니다.
- 현재 공개 클러스터와 Argo CD 연결은 포함하지 않습니다. 연결 후에는 Git 매니페스트의 이미지 SHA 변경을 배포·롤백의 정본으로 사용합니다.

세부 흐름과 현재 구현 범위는 [DevOps / GitOps 운영 기준](docs/DEVOPS_GITOPS.md)을 참고하세요.

## 로컬 실행 준비

필수 도구는 Docker Desktop, k3d, kubectl, Python 3.12/uv, Node.js 22.12+, Java 21입니다. 로컬 LLM 실행에는 Ollama와 `exaone3.5:7.8b`, 임베딩에는 `bge-m3`를 사용합니다.

```bash
cp .env.example .env
```

`.env`의 `LITELLM_MASTER_KEY`와 `POSTGRES_PASSWORD`에 로컬 전용 임의 값을 넣은 뒤 다음 순서로 인프라를 준비합니다.

```bash
cd 실습산출물/1주차
bash app/scripts/cluster-up.sh
bash app/scripts/apply-schemas.sh
bash app/scripts/verify-infra.sh
```

서비스별 실행·시험 방법은 각 서비스의 README와 [`실습산출물/1주차/00_산출물목록.md`](실습산출물/1주차/00_산출물목록.md)를 참고하세요.

## 공개 데이터 원칙

- 실제 설비 데이터와 회사 내부 데이터는 사용하지 않습니다.
- `.env`, 인증서, 키, 로컬 캐시와 빌드 결과는 Git에서 제외합니다.
- 논문·보고서에서 로컬로 추출한 전문은 `data/local/`에만 두며 공개 저장소에 포함하지 않습니다.
- 강의 원문과 강의 프롬프트에서 파생된 실습 프롬프트는 로컬에만 두고 공개 저장소에서 제외합니다.
- 수집한 뉴스 본문은 공개하지 않고 수집 코드와 집계 보고서만 제공합니다.
- 대용량 합성 원시 데이터는 생성 스크립트와 manifest만 남기고 다시 생성할 수 있게 합니다.
- 예제 전화번호·이메일·주민번호는 PII 마스킹 시험용 가상 값입니다.

## 문서

GitHub 파일 보기에서 일시적인 `503` 오류가 발생하면 각 항목의 **Raw** 링크로 바로 열 수 있습니다.

- [발표 내용 정본](발표/발표내용_정본.md) · [Raw](https://raw.githubusercontent.com/JJang-404/jang_retail-chatbot/main/발표/발표내용_정본.md)
- [1주차 산출물 목록](실습산출물/1주차/00_산출물목록.md) · [Raw](https://raw.githubusercontent.com/JJang-404/jang_retail-chatbot/main/실습산출물/1주차/00_산출물목록.md)
- [2주차 산출물 목록](실습산출물/2주차/00_산출물목록.md) · [Raw](https://raw.githubusercontent.com/JJang-404/jang_retail-chatbot/main/실습산출물/2주차/00_산출물목록.md)
- [아키텍처 설계](실습산출물/1주차/P3_설계/W1-P3-01_아키텍처설계서.md) · [Raw](https://raw.githubusercontent.com/JJang-404/jang_retail-chatbot/main/실습산출물/1주차/P3_설계/W1-P3-01_아키텍처설계서.md)
- [데이터 설계](실습산출물/1주차/P3_설계/W1-P3-02_데이터설계서.md) · [Raw](https://raw.githubusercontent.com/JJang-404/jang_retail-chatbot/main/실습산출물/1주차/P3_설계/W1-P3-02_데이터설계서.md)
- [테스트 시나리오](실습산출물/1주차/P5_테스트/W1-P5-01_테스트시나리오.md) · [Raw](https://raw.githubusercontent.com/JJang-404/jang_retail-chatbot/main/실습산출물/1주차/P5_테스트/W1-P5-01_테스트시나리오.md)
- [DevOps / GitOps 운영 기준](docs/DEVOPS_GITOPS.md) · [Raw](https://raw.githubusercontent.com/JJang-404/jang_retail-chatbot/main/docs/DEVOPS_GITOPS.md)

## 보안 주의

이 저장소의 기본 설정은 로컬 학습·검증용입니다. 외부에 배포할 때는 비밀 관리, 인증·인가, 네트워크 정책, 이미지 서명, TLS, 백업·복구 정책을 별도로 적용해야 합니다.
