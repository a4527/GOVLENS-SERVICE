# C4 Deployment

어느 스택과 IAM Role로 무엇이 배포되고, 인증·비밀값·감사·관측이 어디에 연결되는지 두 장으로 그린다. 데이터 접근(어떤 Role이 DynamoDB·S3·Bedrock을 쓰는지)은 [DESIGN Closed-loop flow](../../DESIGN.md#closed-loop-flow)와 [DATABASE](../DATABASE.md#runtime-access-by-role), 구성 요소 간 호출은 [README 구조 그림](../../../README.md#아키텍처-개요)이 맡는다.

현재 sandbox는 개인 계정 하나(`us-east-1`)에 플랫폼과 고객 workload를 함께 둔다([DEC-0030](../../DECISIONS.md#dec-0030)). 운영에서는 고객 쪽 스택(`*-workload-onboarding`, `*-workload-policy`, 그림의 `*-workload-*`)이 고객 계정에 배포된다. 스택 이름은 `scripts/sandbox-bootstrap.sh`의 `${PROJECT_NAME}-${PLATFORM_ENVIRONMENT}-*` 규칙을 따른다. `◇ planned`는 목표 구조에 있지만 아직 배포되지 않은 연결, 사람 모양 승인 표식은 GitHub Environment의 required reviewers다. 두 그림은 `scripts/generate_deployment_diagrams.py`로 생성하며(README 구조 그림과 같은 아이콘·직선 규칙, `scripts/diagram_kit.py`), 커밋본이 생성 결과와 다르면 `tests/unit/test_architecture_diagram.py`가 실패한다.

## 1. 배포 경로: 누가 무엇을 바꿀 수 있나

![배포 경로: GitHub Environment 승인 → OIDC → IAM Role → 스택](deployment-path.svg)

- 번호는 구성 순서다. 1–3은 `scripts/sandbox-bootstrap.sh`의 `platform`·`foundation`·`customer` 단계이고, 4는 고객 Terraform의 승인된 apply가 만드는 실제 리소스다. 3 onboarding은 고객 Terraform이 돌기 위한 준비물(state·Role)이고 4 workload 자체는 아니다.
- 플랫폼은 GOVLENS-SERVICE의 `platform-*` Environment 승인 → OIDC → deploy Role → CloudFormation execution Role 경로로만 바뀐다.
- 고객 workload는 GOVLENS-CUSTOMER의 `workload-*` Environment에서 도는 apply workflow(terraform-apply Role)만 바꾼다. 플랫폼 Worker는 이 Role을 직접 쓰지 않고 workflow를 dispatch한다.
- Govlens GitHub App은 고객 Terraform 저장소에만 설치하며 Contents·Pull requests·Actions write를 갖고 Workflows 권한은 없다. onboarding의 customer-read Role은 플랫폼 Worker Role만 믿고, 그 trust의 External ID는 플랫폼이 저장소마다 만든 Secret 값을 스택 파라미터로 받은 것이다([ADR-0028](../../adr/ADR-0028-github-app-scope-and-external-id-ownership.md)).
- sandbox의 OIDC provider는 다른 개인 프로젝트의 Terraform이 관리한다. 그 프로젝트를 destroy하기 전에 provider를 그쪽 state에서 빼야 한다([2026-11-27 worklog](../../worklogs/2026-11-27.md)).

## 2. 런타임 보안: 인증 · 비밀값 · 고객 접근 · 감사 · 관측

![런타임 보안: 인증 · 비밀값 · 고객 접근 · 감사 · 관측](runtime-security.svg)

플랫폼 Lambda와 IAM Role (`platform-foundation.yaml`). 같은 Role 안에서 더 좁은 접근은 코드 경계다.

| IAM Role | Lambda | 비밀값 · 고객 접근 |
| --- | --- | --- |
| `ApiRuntimeRole` | API(Domain API + Parent Router), Outbox Sweeper, Apply Completion | GitHub App 자격(Domain API의 commit 확인, `contents: read` token) |
| `PolicyAuthoringRuntimeRole` | Policy Authoring Worker | 없음 |
| `WorkflowRuntimeRole` | Assessment · Remediation · Deployment Worker | GitHub App 자격(용도별 token), read Role External ID, customer-read Role AssumeRole |
| `PreTokenGenerationRole` | Pre-Token Lambda | 없음(로그만) |

- Worker가 고객 AWS에 닿는 방법은 customer-read Role AssumeRole 하나이고, trust에 External ID가 필요하다. 고객 GitHub에는 Secrets Manager의 App 자격으로 발급한 installation token으로만 닿으며, token은 저장소 하나·용도 하나로 좁힌다(읽기 `contents: read`, 조치 PR `contents`·`pull_requests` write, plan/apply 실행 `actions: write`).
- CloudTrail은 Artifact 버킷의 객체 단위 읽기·쓰기를 별도 감사 버킷에 남긴다. 감사 기록에는 객체 key가 남으므로 key에 비밀값·정책 원문·prompt를 넣지 않는다([DATABASE](../DATABASE.md#security-and-tenant-isolation)).
- CloudWatch는 Lambda 로그와 Policy Authoring DLQ 알람 하나가 현재 구현의 전부다. 나머지 알람·지표·추적은 O-01–O-05다.
- Frontend 호스팅(`frontend-spa.yaml`, S3 + CloudFront)과 데모 영상(`demo-video-vod.yaml`) 스택은 sandbox bootstrap 순서에 없어 생략했다.
