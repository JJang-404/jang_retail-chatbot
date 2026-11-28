# W0-11 doctor 종합 게이트 (FMC)

| 항목 | 내용 |
|---|---|
| 문서 ID | W0-11 |
| 주차·단계 | 0주차 · 사전 준비 |
| 작성일 | 2026-11-27 |
| 입력(근거) | 과제 원문 [0주차_사전준비_환경점검_프롬프트.md](../../../실습자료/0주차_사전준비_환경점검_프롬프트.md) W0-11 · 리테일 0주차 결과 [W0-11_doctor.md](../../../실습산출물/0주차/W0-11_doctor.md) · 오늘 재실측 [`W0-11_doctor_2611271632.log`](W0-11_doctor_2611271632.log) |
| 상태 | 검증 |

> FMC는 리테일 실습과 **같은 맥·같은 k3d·같은 Ollama**를 쓴다. 그래서 설치·설정은 다시 하지 않고(리테일 0주차에서 끝남, 링크), 오늘 다시 재서 FMC 기준으로 판정한다(J-5·J-6).

## 과제 요구 → 위치

| 과제 [요청] | 위치 |
|---|---|
| doctor 스크립트(앞 단계 점검 재사용, 읽기 전용, FAIL이면 종료 코드 1) | [`scripts/doctor-fmc.sh`](scripts/doctor-fmc.sh) — 리테일 `doctor.sh`를 **호출해 결과를 가져오고**, FMC 기준이 다른 2행(8080·Ollama 모델)은 다시 판정, FMC 항목 12개 추가 |
| 결과 표·남은 WARN | 아래 |
| 산출물 목록·실습 요약 | [00_산출물목록.md](00_산출물목록.md) · [0주차_실습요약.md](0주차_실습요약.md) |

## 실행

```bash
cd jang_retail-chatbot/실습산출물/0주차
bash scripts/doctor-fmc.sh --full                       # → W0-11_doctor_2611271632.log, 종료 코드 0
OLLAMA_HOST_URL=http://localhost:1 bash scripts/doctor-fmc.sh   # 부정 시험 → W0-11_doctor_부정시험_2611271632.log, 종료 코드 1
```

## 결과 (2611271632, `--full`)

| 항목 | 결과 | 근거 |
|---|---|---|
| 도구 12종 (W0-02) ←리테일 | **WARN** | OK=9 MISSING=0 OUTDATED=3 (외부관리 3) — 업그레이드 대상: gh uv java |
| Claude Code CLI (W0-03) ←리테일 | **PASS** | PASS (세 셸 모두 네이티브 claude, 버전 2.1.332 (Claude Code)) |
| Docker 자원 (W0-04) ←리테일 | **PASS** | CPU 6 / 메모리 9.70 GiB / 스왑 4.0 GiB |
| OLLAMA_BASE_URL (W0-06) ←리테일 | **PASS** | 설정됨 (http://host.docker.internal:11434) |
| .env 키 완비 (W0-09) ←리테일 | **PASS** | 키 15개 일치, 로컬 비밀 3개 설정됨, git 무시됨 (빈 선택 키 11개 — 클라우드 키) |
| gh 로그인 (W0-07) ←리테일 | **PASS** | account JJang-404, repo·workflow 범위 |
| 잠금 이미지 (W0-10) ←리테일 | **PASS** | 총 14개, 실패/없음 0개 |
| 8080 = retail LB (W0-05) | **PASS** | HTTP 200 — 1주차 k3d retail 클러스터가 사용 중(재사용) |
| Ollama 모델 FMC (W0-06) | **PASS** | exaone3.5:7.8b · bge-m3 있음 |
| 생성 호출 exaone3.5:7.8b | **PASS** | 3.8초(첫 호출은 모델 적재 포함) — "설비 데이터 끊김은 설비에서 발생하는 데이터 전송 과정…" |
| 임베딩 차원 bge-m3 | **PASS** | 1024차원(인덱스 설계 1024와 일치) |
| Python 3.12 (uv) | **PASS** | uv 0.13.8 · Python 3.12.16 |
| Node ≥ 20 (시제품 E) | **PASS** | v26.13.1 |
| .NET SDK 7 (C# 학습판) | **PASS** | 6.0.425 7.0.317  |
| 트레이서 PG (fmc-tracer-pg) | **PASS** | Up 2 days · pg_isready OK · 127.0.0.1:55432 |
| k3d retail 노드 | **PASS** | Ready 2/2 (k3d-retail) |
| 디스크 여유 ≥ 30 GiB | **PASS** | 221 GiB |
| 시뮬레이터 계약 게이트 | **PASS** | 계약 v0.2 검사 통과: 6501건, collect_id 중복 0 (레코드 버전: v0.2  |
| FMC 환경 변수 키 (W0-09) | **PASS** | 키 1개 — 설정 0 · 비어 있음 1(비면 코드 기본값 사용) |
| 테스트 fmc-simulator | **PASS** | 48 passed in 7.04s |
| 테스트 fmc-tracer | **PASS** | 13 passed in 8.34s |
| C# 학습판 대조 | **PASS** | 모두 통과 |

**합계: PASS 21 / WARN 1 / FAIL 0 → FMC 1주차 시작 가능**

## 부정 시험

Ollama 주소를 틀리게 주면(`OLLAMA_HOST_URL=http://localhost:1`) 모델·생성·임베딩 3행이 FAIL이 되고 종료 코드 1 — 게이트가 실제로 막는다([`W0-11_doctor_부정시험_2611271632.log`](W0-11_doctor_부정시험_2611271632.log)).

## 리테일 doctor와 판정이 다른 곳

| 항목 | 리테일 doctor(오늘) | FMC doctor | 이유 |
|---|---|---|---|
| 8080 포트 | FAIL(사용 중) | PASS | FMC는 1주차 `retail` 클러스터를 재사용 — LB가 응답하는 것이 정상 |
| Ollama 모델 | FAIL(qwen2.5:3b 없음) | PASS | 생성 모델을 exaone3.5:7.8b로 바꿈(리테일 2주차 결정). FMC 기준은 exaone3.5 + bge-m3 |
| k3d 스모크 | WARN(quick) | (뺌) | 임시 클러스터 리허설은 리테일 W0-05에서 PASS. FMC는 기존 클러스터 노드 Ready로 판정 |

## 남은 WARN

| 항목 | 내용 | 조치 |
|---|---|---|
| 도구 12종 | gh·uv·java 업그레이드 가능 | 선택 — FMC 시험이 지금 버전으로 모두 통과, 올리지 않음 |
