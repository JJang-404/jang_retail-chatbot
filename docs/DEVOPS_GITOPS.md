# DevOps / GitOps 운영 기준

이 문서는 교육자료의 DevOps/GitOps 개선 방향을 이 공개 개인 프로젝트의 실제 구성에 맞게 적용한 기준입니다. 교육자료의 React·Node·ACR 예시는 이 프로젝트의 Vue·Spring Boot·FastAPI·GHCR 구성으로 치환했습니다.

## 브랜치와 Pull Request

| 브랜치 | 용도 | 병합 흐름 |
|---|---|---|
| `main` | 공개·운영 기준선 | `stage` 또는 긴급 `hotfix/*`에서 병합 |
| `stage` | 배포 전 검증 | `develop`에서 병합 |
| `develop` | 통합 개발 | `feature/*`에서 병합 |
| `feature/*` | 기능 단위 작업 | `develop`으로 PR |
| `hotfix/*` | 운영 긴급 수정 | `main`으로 PR 후 `develop`에도 반영 |

개인 프로젝트이므로 교육자료의 AA·PL·PMO 역할 승인을 그대로 재현하지 않습니다. 대신 PR 체크리스트와 CI 성공을 병합 기준으로 사용합니다. GitHub Ruleset을 켤 때는 `main`, `stage`, `develop`에 PR과 필수 상태 검사를 적용하고, 1인 저장소에서 작업을 막지 않도록 필수 승인 인원은 0명으로 둡니다.

## CI와 컨테이너 이미지

`.github/workflows/ci.yml`은 세 브랜치의 push와 PR에서 다음 검사를 수행합니다.

- Vue 3: 의존성 고정 설치, 타입 검사, Vitest, 운영 빌드
- Spring Boot: Java 21, Gradle `check`
- FastAPI/Python: Python 3.12, 잠금 파일 동기화, 바이트코드 검사, Pytest
- PR: 의존성 변경 취약점 검토

`.github/workflows/container-images.yml`은 `v*` 태그 또는 수동 실행에서 8개 서비스 이미지를 빌드해 `ghcr.io/jjang-404/jang_retail-chatbot/*`로 발행합니다. 이미지에는 릴리스 태그와 커밋 SHA 태그를 함께 붙여 재현 가능한 롤백 기준을 남깁니다.

교육자료의 ACR 대신 GHCR을 선택한 이유는 이 저장소가 공개 GitHub 개인 프로젝트이며 Azure 구독·레지스트리 자격 증명이 없기 때문입니다. ACR을 사용할 환경에서는 레지스트리 로그인과 이미지 주소만 교체하고 비밀은 GitHub Environment 또는 OIDC로 공급해야 합니다.

## CD와 GitOps

현재 저장소에는 로컬 k3d용 데이터 인프라 베이스 매니페스트만 있으며, 공개 클러스터·Argo CD·Argo Rollouts 연결 정보는 없습니다. 따라서 CD가 구축된 것으로 표시하지 않습니다.

실제 배포 환경을 연결할 때의 흐름은 다음과 같습니다.

1. 릴리스 태그로 GHCR 이미지를 생성합니다.
2. 환경별 Kustomize 매니페스트에서 이미지 태그를 새 SHA로 변경합니다.
3. PR과 CI를 통과한 매니페스트를 병합합니다.
4. Argo CD가 Git 변경을 동기화합니다.
5. Argo Rollouts의 Blue/Green 분석과 승격을 확인합니다.

롤백은 새 이미지를 다시 빌드하지 않고, 매니페스트의 이미지 태그를 직전 정상 SHA로 되돌리는 PR로 수행합니다. Argo CD 연결 전에는 `kubectl apply -k`와 로컬 검증 스크립트를 사용합니다.

## 공개 저장소 안전 기준

- `.env`, 토큰, 인증서, 클러스터 kubeconfig를 커밋하지 않습니다.
- 실제 설비·사내 데이터와 강의 원문을 커밋하지 않습니다.
- GitHub Actions 비밀은 로그에 출력하지 않습니다.
- 컨테이너는 고정된 베이스 이미지 버전과 비루트 사용자 설정을 유지합니다.
- 외부 배포 전에는 이미지 서명, SBOM, 네트워크 정책, TLS, 백업 정책을 별도로 적용합니다.
