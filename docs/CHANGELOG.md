# Govlens 변경 이력

사용자에게 의미 있는 제품 요구사항과 프로젝트 문서·구조의 변경을 날짜별로 기록한다.

## 2026-11-30

- 개인 sandbox에 플랫폼(foundation, `fixture`)과 고객 onboarding을 배포했다. OIDC trust는 저장소 이름으로 조립하지 않고 GitHub가 실제 발급하는 subject(immutable 형식 포함)를 읽어 쓰며, Foundation 배포는 `OIDC_SUBJECT_PREFIX`가 토큰과 다르면 시작 전에 멈춘다([TROUBLESHOOTING](TROUBLESHOOTING.md)).
- GitHub App 권한을 Contents·Pull requests·Actions write로 정하고(Workflows 없음), Worker가 발급하는 token을 저장소 하나·용도 하나로 좁혔다. customer read Role의 External ID는 플랫폼이 저장소마다 만들어 보관하고 onboarding 스택은 파라미터로만 받는다([ADR-0028](adr/ADR-0028-github-app-scope-and-external-id-ownership.md)). 고객 onboarding 런북을 자격 증명·전달 방식·인계 중심으로 다시 썼다.
- 아키텍처 그림을 정리했다. README 구조 그림은 폭을 줄이고 사람 승인 표식을 넣었고, C4-DEPLOYMENT의 배포 경로·런타임 보안 그림은 같은 아이콘·직선 SVG로 다시 그려 구성 순서 1–4(bootstrap·foundation·onboarding·workload)를 표시한다.

## 2026-11-27

- 배포 이름을 Govlens 서비스는 `platform`, 평가 대상은 `workload`로 나누고 마일스톤 번호를 뺐다. GitHub Environment는 `platform-artifact`·`platform-deploy`·`workload-plan`·`workload-apply`, 배포 변수는 `ASSESSMENT_*`, 템플릿은 `platform-bootstrap`·`platform-foundation`·`workload-onboarding`이다([DEC-0031](DECISIONS.md#dec-0031)). 운영 문서는 `docs/sandbox/PLATFORM_DEPLOYMENT.md`·`WORKLOAD_ONBOARDING.md`, `docs/demo/DEMO-*.md`, `docs/evaluations/GOLDEN-RELEASE-GATE.md`로 옮겼다.

## 2026-11-23

- 개인 sandbox를 단일 AWS 계정으로 운영하기로 했다. Foundation은 유지하고 customer-demo workload만 작업일마다 만들고 지운다. 모든 리소스에 공통 태그 `Owner`·`Project`·`Layer`를 붙인다([DEC-0030](DECISIONS.md#dec-0030)).
- Worker는 LangGraph 없이 일반 Python으로 유지하기로 하고 아키텍처 문서를 구현에 맞췄다([DEC-0029](DECISIONS.md#dec-0029)). LangGraph는 자연어 진입점에만 쓴다.
- 문서 구조와 비밀값 검사 훅을 초기화했다.
- 개인 프로젝트로 전환했다. `dev` 브랜치를 없애고 작업 브랜치 → `main` PR로 CI 규칙을 바꿨다([DEC-0028](DECISIONS.md#dec-0028)).
- 상세 설계는 `docs/design/`, sandbox·데모 런북은 `docs/sandbox/`·`docs/demo/`로 묶었다.
- ADR을 `docs/adr/`로 옮기고 결정 목록(`DECISIONS.md`)을 만들었다. 팀 진행 기록은 `docs/archive/`에 보존하고 남은 일은 `TASKS.md`로 옮겼다.
