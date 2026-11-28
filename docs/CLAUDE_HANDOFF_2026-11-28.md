# Claude 작업 인계 — jang_retail-chatbot

작성일: 2026-11-28 (KST)

이 문서는 Codex 세션에서 완료한 작업을 Claude 세션에 전달하기 위한 기록이다. Claude가 다시 시작할 때 먼저 `git status`와 `git log -3 --oneline`으로 최신 상태를 확인해 달라. 두 세션은 같은 로컬 저장소를 사용할 수 있으므로, 이 문서 작성 이후의 변경 사항은 아래 기록에 포함되지 않을 수 있다.

## 저장소와 현재 기준선

- 로컬 저장소: 이 문서가 들어 있는 `docs/`의 상위 디렉터리 (`jang_retail-chatbot`)
- GitHub: https://github.com/JJang-404/jang_retail-chatbot (Public, 기본 브랜치 `main`)
- 완료 후 원격 `main`, `stage`, `develop`은 모두 커밋 `15e5de5aafe3345b7e5ea002fc9f092ab9215909`를 가리켰다.
- 이 문서 작성 직전 작업 트리는 깨끗했다. 이후 다른 세션에서 만든 변경은 이 문서의 커밋에 포함하지 않았다.

## 완료한 변경

1. 공개 가능한 프로젝트 코드와 합성 데이터 및 산출물을 GitHub에 게시했다 (`2af74b2`). README에 IGM세계경영연구원의 **매치업_클라우드 심화과정**에서 수행한 **개인 프로젝트**라고 명시했다. 기관의 공식 제작물이나 서비스가 아니라는 문구도 넣었다.
2. README의 발표 내용, 데이터 설계, 테스트 시나리오 등의 상대 링크를 정리하고 GitHub 파일 보기에서 일시적인 `503` 오류가 날 때 사용할 Raw 링크를 추가했다 (`3caefe6`).
3. 웹 UI에서 로고 표시를 제거하고 `logo.webp`를 삭제했다. Playwright로 목업 화면 4개를 자동 캡처해 `실습산출물/1주차/app/services/fmc-web/docs/images/`에 넣고 README에 표시했다 (`068e62e`).
4. 로컬 교육자료 `실습자료/DevOps:GitOps 개선사항.png`의 형상관리·CI·CD·롤백 구상을 프로젝트의 실제 기술 스택에 맞게 적용했다 (`6c54907`). `main`·`stage`·`develop` 브랜치를 만들고, `.github/workflows/ci.yml`, `.github/workflows/container-images.yml`, `.github/pull_request_template.md`, `docs/DEVOPS_GITOPS.md`를 추가했다. README의 Node.js 요구 버전도 `package.json`에 맞춰 22.12+로 수정했다.
5. GitHub CI가 발견한 API 계약 불일치를 수정했다. `api-gateway`의 테스트용 `fmc-data.yaml` 복사본을 `실습산출물/1주차/P3_설계/api/fmc-data.yaml` 정본 0.3.0과 바이트 단위로 동기화했다 (`15e5de5`).

## 검증 결과

- 최종 `main` GitHub Actions CI 전체 성공: https://github.com/JJang-404/jang_retail-chatbot/actions/runs/46112506500
- CI 범위: Vue 타입 검사·Vitest·빌드, Java 21의 두 Spring Boot 서비스 Gradle `check`, Python 3.12의 다섯 서비스 Pytest·컴파일 검사. PR에는 의존성 변경 검토 작업이 추가로 실행되도록 설정했다.
- 로컬 Linux/Node 22 컨테이너에서 프런트 206개 테스트와 빌드가 통과했다. Java와 Python 서비스도 검증했다. 게이트웨이 계약 동기화 후 `api-gateway` 테스트 76개가 통과했다.
- 최종 CI가 통과했으므로 README의 CI 배지는 성공 상태를 가리킨다.

## 구현 범위와 주의할 점

- `Container Images` 워크플로는 `v*` 태그 또는 수동 실행 시 8개 서비스 이미지를 GHCR에 발행하도록 설정했다. **릴리스 태그를 생성하거나 이미지 발행 워크플로를 실행하지는 않았다.**
- 교육자료의 ACR 대신 공개 개인 GitHub 저장소에 맞는 GHCR을 선택했다. Azure 구독, 공개 클러스터, Argo CD, Argo Rollouts는 연결되어 있지 않다. 실제 CD와 Blue/Green 배포가 작동한다고 설명하지 말 것. 향후 연결 절차는 `docs/DEVOPS_GITOPS.md`에 기록했다.
- 교육자료 원본 이미지는 `실습자료/` 아래 로컬 파일이며 `.gitignore`로 공개 저장소에서 제외된다. 사용자 요청의 “이미지 기반”은 개선 방향을 참고하라는 뜻으로 처리했다.
- `stage`와 `develop`의 최초 중복 CI 실행은 취소하고 동일 커밋의 `main` CI 전체를 검증했다. 이후 각 브랜치에서 변경이 발생하면 CI 트리거가 동작한다.
- GitHub 브랜치 보호 Ruleset이나 필수 검사 게이트는 아직 설정하지 않았다. 워크플로와 PR 템플릿은 있으나 GitHub에서 병합을 강제로 막는 정책은 별도 설정이 필요하다.

## Claude가 이어서 확인할 것

1. 작업 시작 전 `git status`를 확인하고 Codex와 Claude의 동시 변경을 덮어쓰지 말 것.
2. 새 변경 사항이 있다면 `develop`에서 `feature/*` 브랜치로 작업하고 PR → `stage` → `main` 순서를 고려할 것. 현재 세 원격 브랜치의 기준선은 동일하다.
3. 실제 배포를 요청받으면 먼저 클러스터, 레지스트리 공개 범위, Argo CD 연결 정보와 환경별 매니페스트를 확인할 것. 현재 워크플로 파일만으로 CD가 실행되지는 않는다.
4. 이 문서에 적힌 기준선 이후의 변경은 `git status`와 최신 커밋 기록으로 다시 확인할 것.
