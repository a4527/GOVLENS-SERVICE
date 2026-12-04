# DESIGN — Cloud Governance & Compliance Agent

## Architecture

```text
React SPA (S3 + CloudFront)
→ Cognito (JWT)
→ API Gateway

Customer policy upload
→ customer-scoped S3 original
→ validation + format-specific parser
→ normalized policy artifact
→ extraction request + Policy Authoring Queue
→ Policy Authoring Worker (Governance Control Catalog boundary)
→ Control/Rule review and partial approval
→ Approved Rule Registry + version-pinned Policy Profile
→ Assessment pins the Profile version → Policy Context

Natural-language request
→ API Lambda POST /orchestrate → Parent Orchestrator (Policy Q&A + intent/scope proposal; sync, max 30s)
→ response or user-confirmed Job creation

Explicit Assessment / Remediation / Deployment request
→ API Lambda (single function for all routes; JWT/scope validation, Job + Outbox + WorkflowTask)
→ corresponding SQS Standard Queue + DLQ (3 work attempts; maxReceiveCount 4)
→ corresponding Worker Lambda (plain Python, resumable via DynamoDB checkpoint)
→ Bedrock role-specific Model Profile + constrained tools (Deployment: no model)
Outbox Sweeper (EventBridge rate 1 minute) → re-sends undelivered outbox WorkflowTasks

DynamoDB: Job, revision-bound checkpoint, domain metadata, outbox
S3: policy originals, IaC/AWS snapshots, reports, patches, plans
GitHub App: customer Terraform repository
Deployment Worker → GitHub Actions plan (workflow_dispatch, run polled to completion)
Human approval → outbox PLAN_COMPLETED → Deployment Worker → GitHub Actions apply dispatch
GitHub Actions apply completion event → EventBridge → Apply Completion Lambda
→ Deployment Queue (APPLY_COMPLETED) → Deployment Worker → Post-Deploy Assessment Queue
```

API 진입점(도메인 API와 Parent Router)은 배포 단위로는 Lambda 하나(`ApiRuntimeFunction`)이며
역할 구분은 코드 경계다. Parent Router는 Queue를 소비하거나 장시간 실행을 이어가지 않는다. 역할별 Worker는 Assessment,
Remediation, Deployment 중 자기 작업만 실행한다. SQS는 전달 수단이며 상태 정본은 DynamoDB와
S3이다. 플랫폼은 고객 AWS Account의 `us-east-1`에 배포하며, MVP에서 Backend Lambda와 Worker는
고객 기존 VPC에 연결하지 않는다.

```text
Customer AWS Account (platform deployment; existing Workload VPC not connected)
├── Edge / Frontend: S3 + CloudFront React SPA, Cognito User Pool
├── API: API Gateway HTTP API (JWT authorizer) → API Lambda (domain API + Parent Router)
├── Asynchronous Workflow
│   ├── Policy Authoring SQS + DLQ → Policy Authoring Worker Lambda (dedicated role)
│   ├── Assessment SQS + DLQ → Assessment Worker Lambda (ASSESSMENT)
│   ├── Remediation SQS + DLQ → Remediation Worker Lambda (REMEDIATION)
│   ├── Deployment SQS + DLQ → Deployment Worker Lambda (DEPLOYMENT)
│   └── Outbox Sweeper Lambda (EventBridge schedule)
├── AI / Tools: Bedrock role-specific Model Profiles, Policy Context, AWS Resource Tool (RO), GitHub App
├── State / Artifact / Observability: DynamoDB checkpoint/metadata, S3 artifacts, CloudWatch,
│   artifact-access CloudTrail + audit bucket
└── Deployment integration: GitHub Actions OIDC CI/Plan/approved Apply
    → EventBridge (apply completed) → Apply Completion Lambda → Deployment Queue

Customer Workload (EC2 / RDS / ALB / S3)
└── AWS Resource Tool read-only access or approved GitHub Actions Apply only
```

아키텍처 그림은 `design/architecture/`의 SVG와 아래 흐름 시퀀스다. SVG는 그림마다 `scripts/generate_*_diagram(s).py` 생성 스크립트로 관리하며, 커밋본이 생성 결과와 다르면 `tests/unit/test_architecture_diagram.py`가 실패한다. `◇ planned`는 향후 배포할 연결이며, 사람 모양 표식은 GitHub Environment required reviewers다.

| 그림 | 답하는 질문 | 위치 |
| --- | --- | --- |
| 구조 (C4 Container 요약) | 무엇으로 이루어졌고 누가 누구를 부르나 | [README](../README.md#아키텍처-개요) (`architecture/architecture.svg`) |
| 흐름 (폐루프 시퀀스) | 어떤 순서로 일어나며 그때 무엇을 읽고 쓰나 | 아래 [Closed-loop flow](#closed-loop-flow) |
| 배포 경로 | 누가 어떤 승인·OIDC·Role로 플랫폼과 workload를 바꾸나, 구성 순서 1–4 | [RUNBOOK](RUNBOOK.md#0-전체-순서) (`architecture/deployment-path.svg`) |
| 런타임 보안 | 인증·비밀값·고객 접근·감사·관측이 어디에 연결되나 | 아래 [Security](#security) (`architecture/runtime-security.svg`) |
| 정책 문서와 Rule | 원본을 어떻게 파싱하고 Rule·Profile·Evidence에 연결하나 | 아래 [정책 문서와 평가 Rule](#정책-문서와-평가-rule) (`architecture/policy-rule-flow.svg`) |

## 정책 문서와 평가 Rule

![가상의 XLSX 정책 행이 Domain API에서 정규화되고, Policy Authoring Worker와 Bedrock에서 Rule 후보로 매핑된 뒤, 관리자 승인과 Profile 게시를 거쳐 Assessment Worker의 AWS 판정과 Evidence에 쓰이는 과정](design/architecture/policy-rule-flow.svg)

지원 형식과 참조 계약은 [POLICY_INGESTION.md](design/POLICY_INGESTION.md), ISMS-P 기준선은 [ADR-0026](adr/ADR-0026-isms-p-as-operator-baseline.md)과 [ADR-0030](adr/ADR-0030-account-level-technical-controls.md)에서 정의한다. 그림은 `scripts/generate_policy_rule_diagram.py`로 생성한다.

## Closed-loop flow

폐루프 한 바퀴를 단계별 시퀀스 다이어그램 다섯 장으로 나눈다(단계 번호는 README 구조 그림의 배지와 같다). 각 그림에는 그 단계에 나오는 참여자만 둔다. 화살표가 DynamoDB·S3로 가면 쓰기, 저장소에서 나오면 읽기다. 역할별 접근 범위의 근거는 [DATABASE "Runtime access by role"](design/DATABASE.md#runtime-access-by-role)이다. `◇ planned`는 목표 구조에 있지만 아직 배포되지 않은 연결이다.

공통 규칙:

- 모든 `WorkflowTask`는 Domain API가 Job과 Outbox를 한 트랜잭션으로 기록한 뒤 SQS로 보낸다. 전송이 실패하면 Outbox Sweeper(EventBridge 1분 스케줄)가 다시 보낸다.
- Worker는 Task를 받으면 먼저 DynamoDB에서 Job revision과 checkpoint를 읽는다. 오래된 revision이면 아무것도 하지 않는다. 그림에서는 이 공통 단계를 생략한다.
- 자연어 요청(`/orchestrate`)의 Parent Router는 Policy Context Tool과 Bedrock으로 답하거나 아래 요청 중 하나를 *제안*할 뿐 Job을 만들지 않는다.

### 1. 정책 → 승인된 Rule (Policy Authoring)

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 120, "actorMargin": 30, "boxMargin": 8, "messageFontSize": 15, "noteFontSize": 14, "actorFontSize": 14}}}%%
sequenceDiagram
    autonumber
    actor U as User
    participant API as Domain API
    participant S3
    participant DB as DynamoDB
    participant W as Policy Authoring Worker
    participant BR as Bedrock
    U->>API: 업로드 세션 요청
    API->>DB: ingestion record
    API-->>U: presigned URL
    U->>S3: 정책 원문 업로드 (직접)
    U->>API: 처리 요청
    S3->>API: 원문 읽기
    API->>S3: 형식 검증 · 파싱 → 정규화본 쓰기
    API->>DB: 처리 상태 · hash
    U->>API: Rule 후보 추출 요청
    API->>DB: 추출 요청 기록
    API-)W: WorkflowTask (SQS)
    S3->>W: 정규화본 읽기
    W->>BR: Rule 후보 추출
    W->>DB: 후보 · 미지원 · 거부 결과
    U->>API: 후보 검토 · 부분 승인 · Profile 게시
    API->>DB: Catalog(승인 Rule version) · Profile(Rule allow-list)
```

### 2. 평가: IaC · AWS 실제 · drift (Assessment)

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 120, "actorMargin": 30, "boxMargin": 8, "messageFontSize": 15, "noteFontSize": 14, "actorFontSize": 14}}}%%
sequenceDiagram
    autonumber
    actor U as User
    participant API as Domain API
    participant DB as DynamoDB
    participant W as Assessment Worker
    participant T as Policy Context Tool
    participant GH as GitHub
    participant AWS as Customer AWS
    participant BR as Bedrock
    U->>API: POST /assessments (Profile · Repository · Account)
    API->>DB: scope 확인 · Job + Outbox
    API-)W: WorkflowTask (SQS)
    W->>T: Profile version 고정
    DB->>T: Catalog에서 그 Profile의 Rule만 읽기
    T-->>W: Rule + SourceReference
    GH->>W: IaC 읽기 (GET)
    AWS->>W: AWS Resource Tool 조회 (읽기 전용)
    W->>BR: 코드로 판정 못 한 해석만
    W->>DB: 판정 · Finding · report
    Note over DB,W: 남은 시간 3분이면 checkpoint 저장 후 재큐잉
    Note over W,AWS: IaC · AWS snapshot의 S3 저장은 ◇ planned
```

### 3. 조치 PR (Remediation)

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 120, "actorMargin": 30, "boxMargin": 8, "messageFontSize": 15, "noteFontSize": 14, "actorFontSize": 14}}}%%
sequenceDiagram
    autonumber
    actor U as User
    participant API as Domain API
    participant DB as DynamoDB
    participant W as Remediation Worker
    participant GH as GitHub
    participant BR as Bedrock
    participant S3
    U->>API: Finding 조치 요청
    API->>DB: Remediation context · Job + Outbox
    API-)W: WorkflowTask (SQS)
    DB->>W: Remediation context 읽기
    GH->>W: 현재 IaC 읽기 (GET)
    W->>BR: Terraform patch 생성
    W->>S3: patch ◇ planned
    W->>GH: GitHub App: branch · commit · PR
    W->>DB: 결과 · PR 사실
```

### 4. plan → 사람 승인 → apply (Deployment, 모델 없음)

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 120, "actorMargin": 30, "boxMargin": 8, "messageFontSize": 15, "noteFontSize": 14, "actorFontSize": 14}}}%%
sequenceDiagram
    autonumber
    actor U as User
    participant API as Domain API
    participant DB as DynamoDB
    participant W as Deployment Worker
    participant GA as GitHub Actions
    participant AWS as Customer AWS
    participant EB as Apply Completion
    U->>API: 배포 요청 (PR 기준)
    API->>DB: Deployment · Job + Outbox
    API-)W: WorkflowTask RUN_DEPLOYMENT
    W->>GA: plan dispatch · 완료까지 조회
    W->>DB: plan facts (commit_sha · plan_hash)
    U->>API: 사람 승인
    API->>DB: 승인 기록 · Outbox
    API-)W: WorkflowTask PLAN_COMPLETED
    DB->>W: 승인된 commit_sha · plan_hash 재검증
    W->>GA: apply dispatch
    GA->>AWS: 승인된 apply (유일한 쓰기)
    GA-)EB: 완료 Event (EventBridge) ◇ planned
    EB->>DB: 검증 좌표 조건부 write (run_id)
    EB-)W: APPLY_COMPLETED (SQS)
    GA->>W: run_id로 run 재조회 · 대조
    W->>DB: run facts VERIFIED
    Note over W,GA: plan artifact의 S3 저장은 ◇ planned
```

### 5. Post-Deploy 재평가

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 120, "actorMargin": 30, "boxMargin": 8, "messageFontSize": 15, "noteFontSize": 14, "actorFontSize": 14}}}%%
sequenceDiagram
    autonumber
    participant DW as Deployment Worker
    participant DB as DynamoDB
    participant AW as Assessment Worker
    DW->>DB: 검증 Assessment 생성 (원 평가의 Profile · Model Profile 고정)
    DW-)AW: WorkflowTask (Assessment SQS)
    Note over AW: 2단계와 같은 순서로 평가
    AW->>DB: 결과 · 원 평가와의 비교
```

## Components

- Frontend: React SPA. UI는 권한별 노출만 제어하고 Authorization은 Backend가 강제한다.
- Backend: Auth/User, Job/Assessment, Policy/Rule, GitHub/Remediation, Approval/Deployment Lambda로 분리한다.
- Workflow: Parent Orchestrator(`agent/agents/parent_orchestrator.py`)는 API Lambda 안에서 자연어
  Orchestration과 Policy Q&A만 맡고, Bedrock을 직접 호출하는 일반 Python이다([DEC-0035](DECISIONS.md#dec-0035)).
  `ASSESSMENT`, `REMEDIATION`, `DEPLOYMENT` Worker도 그래프 엔진 없이 일반 Python으로
  SQS·DynamoDB checkpoint 위에서 실행한다([DEC-0029](DECISIONS.md#dec-0029), ADR-0013). C가
  Assessment/Remediation Agent와 Worker orchestration을 소유하고, D는 injected GitHub/Terraform 실행
  port와 Deployment Worker를 소유한다. 명시적 UI/API 요청은 대응 Workflow로 직접 진입하고, 자연어
  요청만 Parent Orchestrator Agent를 거쳐 의도·후보 scope에 맞는 Workflow를 제안한다.
- Storage: DynamoDB에는 상태와 메타데이터, S3에는 대형 Artifact를 저장한다.
- Policy ingestion: 고객 정책 원본은 immutable S3 Artifact로 보존하고 비동기 검증·형식별 Parser가
  공통 Policy Document로 정규화한다. 원본 업로드만으로 Assessment에 활성화하지 않으며, 사람이
  승인한 Source/Rule/Profile version만 Policy Context가 사용한다. 상세 경계는
  `docs/design/POLICY_INGESTION.md`가 정본이다.
- Policy authoring: 정규화된 문서에서 Rule 후보를 만드는 것은 전용 큐와 전용 IAM Role을 갖는
  Policy Authoring Worker다. 제품이 평가할 수 있는 범위는 code-owned Governance Control
  Catalog가 정의하며, AI는 그 경계 안에서 제안만 하고 판정·심각도·점수를 만들지 않는다. 정책
  원문을 읽는 권한과 고객 AWS 계정을 읽는 권한을 한 Role에 두지 않는다. 상세 결정은 ADR-0023이
  정본이다.
- Policy runtime: Assessment는 고객 partition의 **승인된** Rule만 평가한다. 어떤 Profile을 쓸 수
  있는지는 Policy Catalog가 정하고(배포 구성이 아니다), 어떤 판본을 쓸지는 Assessment 생성 시점에
  고정한다.
- Async execution: Assessment, Remediation, Deployment Worker는 역할별 SQS Standard
  Queue에서 `WorkflowTask`를 받아 실행한다. GitHub Actions의 Plan/Apply 완료 Event는
  EventBridge가 Deployment Queue로 전달한다.
- Tools: Policy Context, External Evidence, GitHub Integration, AWS Resource(Read Only)로 제한한다.

## Responsibility boundary

Code는 Customer/AWS Account/Repository/Policy Profile 범위, Tool 권한, 출력 스키마, 점수 범위, Evidence reference, 상태 저장, Coverage를 검증한다. AI Evaluator는 승인된 Rule 하나에 대해 판정(status), Rationale, 그리고 허용된 Evidence 부분집합만 선택한다. **적용 Rule은 Profile allow-list가, Severity는 승인된 Rule이, Perspective·버전·Model Profile은 Runtime이 정하며 AI가 고르지 않는다** (`apps/backend/assessment/bedrock.py`). AWS Actual 관점은 Rule의 `required_evidence`가 가리키는 문서 경로를 모델 호출 전에 검사해 근거가 없으면 Code가 `INSUFFICIENT_EVIDENCE`를 기록한다(ADR-0023 §2). `score`는 모델이 정하지 않고 Runtime이 status에서 정한다(PASS 100, FAIL 0, 판정이 아닌 status 0 — ADR-0024, [CONTRACTS](design/CONTRACTS.md)).

Parent Orchestrator Agent는 자연어 요청의 의도와 후보 selector를 해석한다. 정책 질의는
Parent 안에서 Policy Q&A로 처리하고, 실행 의도는 Assessment, Remediation, Deployment 중
하나를 제안한다. Parent는 직접 Job을 생성하거나 권한을 결정하지 않는다. Backend가 JWT
scope와 입력 Contract를 검증하고, Assessment·Remediation·Deployment 실행에는 사용자
확인을 요구한다. 명시적 UI/API 요청에는 Parent를 거치지 않는 결정적 진입 경로를 사용한다.
Parent(Policy Q&A 포함), Assessment, Remediation, Deployment에는 역할별로 승인된 Model
Profile을 고정한다. 각 Profile은 Model ID/Version, Prompt/Rubric Version, Golden Dataset
평가 결과와 승인 이력을 가지며, 변경 시 품질 Gate를 다시 통과해야 한다.

## State and execution

Parent State에는 전체 Artifact가 아닌 `job_id`, `user_id`, `repository_id`, `policy_profile_id`, `assessment_id`, `finding_id`, `remediation_id`, `deployment_id`, `current_step`, `approval_status`만 둔다. 장시간 Assessment/Remediation은 `202 + job_id`로 추적한다.

Initial Assessment는 Terraform Snapshot과 Read-Only AWS Snapshot을 같은 관리 대상에
매핑한 뒤, `IAC`, `AWS_ACTUAL`, `DRIFT` 관점의 `Resource × Rule` 결과를 별도로
생성한다. `DRIFT`는 IaC와 Actual의 불일치를 나타내는 Finding 근거이며, AI나 Runtime에
직접 Write 권한을 주지 않는다. IaC가 안전하지 않으면 Remediation은 IaC를 원하는 안전한
상태로 수정한다. IaC가 이미 안전하고 Actual만 drift된 경우에는 Patch 없이 현재 IaC
commit을 동기화 대상으로 삼는다. Deployment Readiness는 refresh된 Terraform Plan으로
Patch 또는 동기화 대상이 현재 Actual에 적용 가능한지 검증한다. Human Approval 뒤 Apply가
Actual을 변경하며, Post-Deploy Verification이 Actual Compliance와 Drift 해소를 확인한다.
Terraform 관리 밖이거나 안전한 매핑이 없는 리소스는 `MANUAL_REVIEW`로 남긴다.

INITIAL의 `InitialIaCEvaluator`는 고정 commit의 root HCL을 한 번 파싱한다. S3·RDS의 명시적
식별자 또는 승인 설정의 `terraform_address`로 대상을 연결한다. ALB의 access logs는 승인된
주소가 필요하다. S3 보조 리소스는 동일 버킷 이름이나 해당 버킷의 직접 참조로 연결한다.
Catalog capability의 `plan_paths`와 술어를 재사용하며, 필요한 경로가 모두 명시적 값일 때
`decided_by: CODE`와 `terraform:<file>#<address>`를 남긴다. 모듈·override·불완전한 스냅숏,
동적 블록·식, 충돌하거나 누락된 근거, 별도 리소스 연결이 필요한 속성은 모델 경로로 보낸다.
Terraform과 provider는 실행하지 않는다. [ADR-0031](adr/ADR-0031-initial-assessment-static-terraform.md)

Remediation action의 정본은 B의 `RemediationDecision` 하나다. A는 customer-scoped target과
만료되는 예외를 읽어 판정하고 context/decision/Job/Outbox/audit를 저장한다. C Remediation Worker는
revision-bound authoritative work를 다시 읽어 `TERRAFORM_PATCH`에는 injected Patch port,
`ACTUAL_SYNC`에는 injected Sync port 하나만 호출한다. `MANUAL_REVIEW`와 `SUPPRESSED`는 Job을 만들지
않는다. D의 `RUN_DEPLOYMENT`는 이 단계와 분리된 Deployment Worker 명령이다.

승인 배포 경계는 ADR-0019가 `Accepted`로 정의하고, Post-Deploy Verification 비교 경계는
ADR-0020이 `Accepted`로 정의한다. Deployment는 A가 발급한
`deployment_id`로 시작해 `PLAN_REQUESTED → PLAN_COMPLETED → READINESS_EVALUATED →
WAITING_APPROVAL → APPROVED → APPLYING → APPLIED → VERIFYING → VERIFIED`를 거치고,
`BLOCKED`, `MANUAL_REVIEW`, `REJECTED`, `VERIFICATION_INDETERMINATE`로 분기한다. 이 값은 저장하지
않고 `JobStatus`·`JobCurrentStep`·approval/rejection/run/verification record에서 read 시
`derive_deployment_status()`로 파생한다. 하나의
Deployment는 하나의 Job이며 Job의 write-once `assessment_id`는 검증 Assessment를 가리킨다. 원
Assessment는 Deployment record가 참조한다. Post-Deploy Verification은 원 Assessment를 덮어쓰지 않고
`phase`, `source_assessment_id`, `deployment_id`를 가진 새 Assessment로 저장하며, 원 Assessment와 같은
Policy Profile version·`model_profile_id`·`rubric_version`으로 같은 평가 계획을 다시 평가한다. 변화가
인프라 개선인지 모델 차이인지 구분할 수 없게 되므로 최신 Profile로 재평가하지 않는다. 재평가는 apply
완료 확인 직후 지연 없이 1회차를 읽고, 기대와 다른 Actual만 15초·45초 간격으로 총 세 번까지
재조회한다. 재조회는 **immutable write 앞에서** 끝내고 최종 읽기값 하나만 결과로 쓴다 — 결과를 쓴
뒤 재시도하면 같은 result SK에 두 번째 조건부 write가 들어가 충돌한다. 세 번 뒤에도 다르면
`VERIFICATION_FAILED`가 아니라 `VERIFICATION_INDETERMINATE`로 사람에게 보낸다. AWS 전파 지연을 정책
위반으로 확정하지 않는다. Finding 해소 여부와 점수·Coverage 변화는 AI 판정이 아니라 두 immutable
Assessment의 결정적 비교이며, planned 평가 집합이나 Profile/rubric이 다르면 delta를 만들지 않고
비교 불가로 표시한다.

Assessment, Remediation, Deployment API는 검증·Job 저장 후 대응 Queue에 최소
`WorkflowTask(job_id, expected_revision, command)`만 전송하고 `202 + job_id`를 반환한다.
Queue는 진행 상태를 보관하지 않는다. Worker는 DynamoDB에서 revision-bound checkpoint를
읽고 S3 Artifact 참조를 복원한 뒤, Assessment는 리소스 하나의 Rule 묶음만 처리한다.
Lambda timeout은 15분이되, 남은 시간이 3분이 되면 Worker는 새 작업을 시작하지 않고
checkpoint를 조건부 저장한 뒤 다음 `WorkflowTask`를 Queue에 전송하고 종료한다.

Parent는 긴 Policy Q&A Job을 만들지 않는다. Policy Q&A와 자연어 routing은 30초 이내의
동기 응답 예산으로 제한하며, 이를 충족할 수 없는 질문에는 범위를 좁혀 달라고 요청한다.
일시적인 AWS/Bedrock/GitHub 오류는 작업별로 총 세 번 시도한다. Worker는 SQS
`ApproximateReceiveCount`로 몇 번째 시도인지 보고, 세 번째 시도에서도 실패하면 `FAILED`를
기록하고 message를 소비한다. 세 번째 시도 도중 Lambda가 시간 초과·메모리 부족으로 죽으면 네 번째
배달에서 일을 하지 않고 `FAILED`(`RETRIES_EXHAUSTED`)만 기록한다. 기록 대상은 Assessment·Deployment는
Job, Remediation은 record와 Job, 정책 추출은 추출 요청(후보 조회가 `FAILED`)이다. 그래서
`maxReceiveCount`는 4이고 DLQ에는 실패 기록조차 못 한 message(저장소 장애, 깨진 payload)만
간다(`apps/backend/jobs/attempts.py`). Contract·scope·권한 오류는 재시도하지 않는다. Terraform Apply는 자동 재시도하지
않고, 결과가 불명확하면 AWS Actual과 Terraform 상태를 재조회한 뒤 `MANUAL_REVIEW`와 새
승인으로 처리한다. Admin 재시도는 실패 이력을 보존한 새 Job revision과 Queue 메시지를 만든다.

## Security

![런타임 보안: 인증 · 비밀값 · 고객 접근 · 감사 · 관측](design/architecture/runtime-security.svg)

플랫폼 Lambda와 IAM Role(`platform-foundation.yaml`). 같은 Role 안에서 더 좁은 접근은 코드 경계다. 데이터 접근(어떤 Role이 DynamoDB·S3·Bedrock을 쓰는지)은 [DATABASE](design/DATABASE.md#runtime-access-by-role)가 정본이다.

| IAM Role | Lambda | 비밀값 · 고객 접근 |
| --- | --- | --- |
| `ApiRuntimeRole` | API(Domain API + Parent Router), Outbox Sweeper, Apply Completion | GitHub App 자격(Domain API의 commit 확인, `contents: read` token) |
| `PolicyAuthoringRuntimeRole` | Policy Authoring Worker | 없음 |
| `WorkflowRuntimeRole` | Assessment · Remediation · Deployment Worker | GitHub App 자격(용도별 token), customer-read Role AssumeRole |
| `PreTokenGenerationRole` | Pre-Token Lambda | 없음(로그만) |

- Worker가 고객 AWS에 닿는 방법은 customer-read Role AssumeRole 하나이고, 그 trust는 Worker Role ARN 하나만 믿는다. External ID는 쓰지 않는다([ADR-0029](adr/ADR-0029-no-external-id-in-customer-deployed-platform.md)). 고객 GitHub에는 Secrets Manager의 App 자격으로 발급한 installation token으로만 닿으며, token은 저장소 하나·용도 하나로 좁힌다(읽기 `contents: read`, 조치 PR `contents`·`pull_requests` write, plan/apply 실행 `actions: write`).
- CloudTrail은 Artifact 버킷의 객체 단위 읽기·쓰기를 별도 감사 버킷에 남긴다. 감사 기록에는 객체 key가 남으므로 key에 비밀값·정책 원문·prompt를 넣지 않는다([DATABASE](design/DATABASE.md#security-and-tenant-isolation)).
- Worker 실패는 SQS 배달 횟수로 끝맺는다. 세 번째 시도 실패·시도 초과 배달은 `FAILED`로 기록하고 DLQ에는 기록조차 못 한 message만 간다([DEC-0039](DECISIONS.md#dec-0039)).
- CloudWatch는 Lambda 구조화 로그, 핵심 알람, EMF 지표(Bedrock·판정·재배달), X-Ray 분산 추적이 현재 구현이다. 데모 관측 live source는 O-05다.
- 그림에서 Frontend 호스팅(`frontend-spa.yaml`) 스택은 bootstrap 순서에 없어 생략했다. 배포 절차는 [RUNBOOK](RUNBOOK.md)이 정본이다.

- `AgentRuntimeRole`: Customer Workload 읽기 전용 및 필요한 App Data
- `TerraformPlanRole`: plan에 필요한 읽기 중심 권한
- `TerraformDeploymentRole`: 제한된 Infrastructure write
- 고객 AWS Account의 Read-only Role AssumeRole은 배포 설정에 적힌 Role ARN에만 하고, 그 Role의
  trust는 Worker Role ARN 하나만 믿는다. 플랫폼이 고객 자기 계정에 설치되고 호출자가 Role ARN을
  고를 수 없으므로 `ExternalId`가 막는 confused deputy가 생기지 않아 쓰지 않는다(DEC-0034). 임시
  자격증명은 만료 60초 전까지만 메모리에 재사용한다. 자격증명 획득은 서비스별 read adapter가
  공유하는 한 곳(`AssumeRoleReadSession`)에만 있다 — Resource 유형을 늘리는 것이 두 번째, 더 약한
  자격증명 경로를 만들 수 없어야 한다.
- Actual 상태 read는 유형별 adapter(S3/EC2/RDS/ALB/계정)로 나뉘고 `resource_type` 분배는
  `ResourceTypeRoutingAwsResourceTool`의 등록 목록으로만 이뤄진다. 등록되지 않은 유형은 빈 결과가
  아니라 실패다. **Assessment Worker와 Deployment Worker는 같은 factory
  (`build_actual_resource_tool`)로 이 도구를 만든다** — 배포 후 Actual 재조회(ADR-0020)가 평가와
  다른 유형 집합을 읽으면 검증이 어떤 유형을 조용히 건너뛴다. `DeploymentTarget.resource_types`도
  같은 어휘(`AWS::S3::Bucket` 형태)로 검증한다. Terraform type 이름(`aws_s3_bucket`)은 거부한다.
- adapter는 응답을 필드 allow-list로 투영하므로 `UserData`, key 이름, tag 값, `MasterUsername`,
  `Endpoint`처럼 평가 근거가 아닌 값은 근거 문서·모델 입력·저장 evidence 어디에도 들어가지 않는다.
  목록은 Rule이 인용하는 필드와 정확히 같으며, 어떤 Rule도 묻지 않는 상태(idle timeout 등)는
  넣지 않는다. RDS의 MultiAZ·백업 보존은 ISMS-P 2.12.1·2.9.3 근거로 실린다(Aurora는 MultiAZ를 싣지 않아
  미판정). 배포는 설정에 선언된 유형의 adapter만 만들고, 고객 read Role에는 그 유형의
  read action만 필요하다.
- **계정 좌표(ADR-0030).** 계정 단위 기술 통제(root MFA·액세스 키, 비밀번호 정책, CloudTrail,
  GuardDuty, Inspector, KMS 교체)는 `AWS::Account::SecurityPosture` 좌표 하나(`resource_id` = 계정 ID)로
  평가한다. 이 좌표는 배포 설정이 아니라 대상의 `aws_account_id`에서 만들어지고(`AssessmentTarget.
  assessed_resources`, 설정에 적으면 거부), Profile에 계정 Rule이 없으면 계획에서 빠진다. adapter는
  부재를 0/false로 투영해 "아무것도 켜지 않음"이 FAIL이 되게 하고, 권한 거부는 그 서비스 절만 비워
  해당 Rule만 `INSUFFICIENT_EVIDENCE`로 남긴다. 계정 Rule은 AWS 관점만 갖는다(IAC·DRIFT 없음). RDS의 접근 범위 Rule은 연결된 VPC 보안 그룹의 실제 ingress가 근거이므로
  RDS adapter가 `rds:DescribeDBInstances`와 `ec2:DescribeSecurityGroups`를 함께 사용한다. S3
  adapter는 public-access-block·암호화 외에 bucket policy 본문·ownership controls·logging을
  읽고(`GetBucketPolicy`/`GetBucketOwnershipControls`/`GetBucketLogging`), EC2 adapter는 인스턴스
  서브넷의 `MapPublicIpOnLaunch`를 읽는다(`DescribeSubnets`) — 그 값이 없던 좌표에서 모델은
  다른 field를 근거로 삼거나 `OUT_OF_SCOPE`로 회피했다(ADR-0024). "설정 없음"은 field 부재가
  아니라 명시된 값(`present=false`, `enabled=false`, S3 기본 `ObjectWriter`)으로 투영한다.
- 목록 조회는 continuation token을 끝까지 따라가며, 페이지 상한을 넘으면 부분 목록을 돌려주지 않고
  실패한다. 한 리소스의 부분 응답(인스턴스가 붙인 볼륨 중 일부만 돌아온 경우)도 거부한다. 잘린
  근거는 준수 근거와 구별되지 않는다.
- `GitHubWorkflowEventRole`: GitHub Actions OIDC에서 Plan/Apply 완료 Event만 EventBridge에
  게시하는 최소 권한
- 고객 관리자는 첫 배포 전에 제공된 bootstrap stack을 한 번 실행해 GitHub OIDC deployment role,
  versioned Lambda-code bucket, CloudFormation execution role을 만든다. GitHub OIDC trust는
  정확한 repository와 두 protected Environment subject로 제한하며, bootstrap은 customer workload
  접근 권한을 만들지 않는다.
- platform foundation 배포는 서로 다른 두 protected GitHub Environment를 사용한다. 첫 job은 expected
  AWS account를 OIDC action, STS caller identity, S3 expected-owner 조건으로 검증하고 Lambda ZIP을
  commit-qualified key에 조건부 생성 또는 exact metadata/checksum으로 재사용한다. 두 번째
  Environment에서 사람이 commit/key/SHA-256/S3 Version ID를 승인한 뒤, 배포 job이 exact version을
  재검증하고 모든 Lambda에 고정한다.
- Apply 전 승인한 `commit_sha`와 `plan_hash`를 재검증한다.
- (ADR-0019, `Accepted`) 승인 대상 plan artifact는 `terraform show -json`의 `resource_changes[]`를
  **허용 목록으로 투영한** canonical JSON 바이트이며 `plan_hash`는 그 SHA-256이다. 제외 목록은 열린
  집합이라 Provider가 필드를 늘리면 재현성이 조용히 깨진다. 이 투영이
  `has_destructive_changes`(`delete` 또는 비어 있지 않은 `replace_paths`)의 유일한 산출 근거이기도
  하다. `show -json` 원본과 binary saved plan은 각각 별도 artifact로 두고 apply는 saved plan만
  적용한다. Apply 직전에는 `plan_hash`와 함께 plan 시점의 Terraform **state `lineage`·`serial`**도
  재검증한다. hash 일치는 같은 계획을 보장하지만 같은 state를 보장하지 않고, `serial` 단독으로는
  state 재생성을 잡지 못한다.
- (ADR-0019, `Accepted`) Terraform state는 고객 bootstrap stack이 만드는 별도 S3 bucket과 DynamoDB
  lock table에 두고 state key를 `(repository_id, workspace)`로 분리한다. apply 대상 commit은 default
  branch의 merge commit이며 PR head commit의 plan은 승인 대상이 아니다.
- (ADR-0019, `Accepted`) 고객 repository의 plan/apply workflow는 `ci/terraform/` template으로 제공하고
  고객 관리자가 1회 수동 설치한다. GitHub App은 `contents`/`pull_requests`/`actions` write를 갖고
  `workflows: write`는 요청하지 않는다. App이 workflow를 쓸 수 있으면 승인 경계를 우회한 임의 코드
  실행 경로가 생긴다. Worker는 저장된 App 자격으로 대상 저장소 하나·용도 하나로 좁힌 installation
  token을 발급한다(ADR-0028, `Accepted`). customer read Role에는 External ID를 두지 않는다(DEC-0034가
  ADR-0028 §3을 대체).
- (ADR-0019, `Accepted`) 승인은 apply를 트리거하지 않는다. A는 승인 record와 dispatch outbox만 쓰고 D
  Deployment Worker가 재검증 뒤 dispatch한다. 이중 apply는 `APPROVED → APPLYING` 조건부 전이로 막는다.
  Plan/Apply 완료 Event는 신호일 뿐이며 D가 `run_id`로 Actions run을 다시 읽어 대조한다. GitHub
  Actions에 DynamoDB write 권한을 주지 않는다.
- synthetic fixture 모드의 Worker는 packaged synthetic fixture만 처리하며 ArtifactBucket 접근 권한을 갖지 않는다.
  고객 artifact 접근은 tenant-scoped runtime identity가 구현·검토된 뒤에만 허용한다
  (ADR-0014).
- AI 출력은 Schema/Evidence/Permission/ID 검증과 CI, plan, Human Approval을 통과해야 한다.

## Observability

![API Runtime 한 장 정리: 배포로 만들어지는 과정, API Gateway 연결, Lambda 안의 처리, 로그가 언제·어떻게 남는지](design/architecture/api-runtime-lifecycle.svg)

그림은 `scripts/generate_api_runtime_diagram.py`로 생성한다. API Lambda 하나를 예로 들었고, 다른 Lambda도 같은 다섯 칸(만들기·연결·사용·로그·이어지는 것)으로 읽는다.

![알람·추적·지표 한 장 정리: 알람 16개와 SNS 메일, X-Ray 함수·하위 구간과 Worker 링크, AWS 기본 지표와 Govlens EMF 지표](design/architecture/alarms-traces-metrics.svg)

그림은 `scripts/generate_observability_diagram.py`로 생성한다. foundation 템플릿과 `packages/common/metrics.py`·`tracing.py` 기준이며, API Lambda에는 알람이 없다는 점처럼 빠진 것도 함께 그렸다.

CloudWatch Metrics/Logs, CloudTrail, X-Ray 또는 OpenTelemetry를 사용한다. 구조화 로그의 상관 키는 `request_id`, `job_id`, `assessment_id`, `rule_id`다. Assessment 성공률, 판정 분포, Lambda 오류/throttle, Bedrock 지연·토큰, Agent Workflow와 Tool 호출, Job 적체, Queue age/DLQ depth, checkpoint·재개 횟수, plan/apply 실패를 관측하고 민감한 Prompt·정책 원문·IaC 전체는 로그에서 마스킹하거나 제외한다. ArtifactBucket의 S3 object read/write는 별도 retained CloudTrail data-event trail과 audit bucket에 기록하며, selector는 artifact bucket만 포함하고 audit destination은 제외한다. Audit event에는 object-key metadata가 남을 수 있으므로 object key에 민감 원문을 넣지 않는다. 실제 고객 배포 전에는 승인된 sandbox에서 controlled artifact Get/Put과 delivered CloudTrail record/log-file validation을 확인한다. 평가마다 Evidence, Tool 호출, Model/Prompt/Rubric/Rule Version, Score, Coverage, Token/Latency/Retry/Validation 결과를 보존한다. Golden 릴리스 게이트의 관측·비용 기록(ADR-0021 §3)은 A가 소유하며, 데모 폐루프 1회 실행의 일곱 항목을 durable 사실에서 조립하는 read-only 경계(`packages/contracts/observability.py`, `DemoRunObservabilityService`)로 제공한다. 이 경계는 값을 지어내지 않고 주입된 source가 돌려준 사실만 묶으며, 값이 비어 있으면 게이트를 미충족으로 판정한다(fail-closed). live CloudWatch/CloudTrail/Cost Explorer adapter는 배포 통합에서 주입한다.

현재 구현은 Artifact 버킷 CloudTrail, DLQ 깊이·큐 대기 시간·Worker 오류·throttle 알람(SNS `OperationsAlarmTopic`), 운영 대시보드(`OperationsDashboard`: 알람 16개 상태, Lambda 8개 실패·throttle·실행·최대 시간, 큐 대기·DLQ, API Gateway 요청·4xx·5xx·응답 시간, Govlens EMF 지표를 합계·최대값으로 고정), Lambda 구조화 로그(JSON·상관 키 네 개, LogGroup 보관 기간은 `LogRetentionDays`)다. API Lambda는 요청마다 route 템플릿·상태·소요 시간과, 응답이 만든 Job의 `job_id`를 한 줄로 남겨 Worker 로그와 `job_id`로 잇는다. 로그는 고정 필드만 출력하고 `extra=` 필드와 긴 메시지를 막아 정책 원문·Prompt·IaC 본문이 남지 않게 한다(`packages/common/structured_logging.py`). 지표는 같은 로그 그룹에 EMF로 쓴다(namespace `Govlens`, `packages/common/metrics.py`). Bedrock 호출은 역할별 호출 수·지연·입출력 토큰·오류, Assessment는 Perspective·Status·DecidedBy별 결과 수와 `EXECUTION_ERROR` 수, SQS Worker는 배달·재배달 수를 남긴다. Worker는 task 중간 checkpoint 없이 멱등 저장으로 재실행하므로 checkpoint·재개 횟수는 SQS 재배달 수로 본다. 차원은 고정 목록이고 고객·리소스·Rule 식별자는 차원이 될 수 없다. 추적은 X-Ray다. Lambda 전부 Active tracing이고 `packages/common/tracing.py`가 boto3 호출과 `urllib` HTTP 호출(GitHub)을 하위 구간으로 남긴다. 하위 구간에는 서비스·operation·리전·HTTP 메서드·`scheme://host`·상태·예외 종류만 들어가고 요청 파라미터·URL 경로·본문·예외 메시지는 들어가지 않는다. API는 HTTP API라 X-Ray를 지원하지 않아 추적은 API Lambda에서 시작하고, Worker는 SQS 소비자라 새 trace로 시작하고, 보내는 쪽이 message 시스템 속성 `AWSTraceHeader`에 현재 추적을 실어 X-Ray가 두 trace를 링크한다(trace map의 점선). 로그 한 줄의 `trace_id`로 로그와 추적을 오간다. 데모 관측 route `GET /deployments/{id}/observability`는 코드·계약·테스트가 있지만 live metric source가 주입되지 않아 배포된 API에서는 늘 404다. 콘솔의 배포 상세는 응답의 일곱 항목과 미수집 상태를 표시한다. live 연결은 O-05에서 한다([TASKS](TASKS.md#관측)).

## Evaluation quality gate

Model, Prompt, Rubric, Rule, Policy Document, Context Retrieval 또는 Tool이 바뀌면 Golden Dataset과 반복 평가를 실행한다. 목표는 PASS/FAIL 정확도, Evidence Reference 정확도, 동일 Case 판정 일치율 각각 90% 이상과 Score 반복 편차 ±10점 이내다.

2026-08-31 Bedrock 전체 모델 선별 및 역할별 반복 호출에 따른 현재 추천과 재현 방법은
`docs/evaluations/BEDROCK_MODEL_SELECTION.md`에 기록한다. 모델 배정은 고정 불변값이 아니며
Golden Case 확장 또는 위 품질 입력 변경 시 같은 절차로 재평가한다.

(ADR-0020) Deployment Readiness는 결정적 Code이며 모델을 호출하지 않는다. Post-Deploy
Verification은 Assessment Profile을 재사용하므로 MVP에서 Deployment 역할 Model Profile을 배정하지
않는다. 벤치마크의 Deployment 후보는 근거 기록으로만 남기고, 결정적 판정 단계를 임의로 LLM화하지
않는다.

(ADR-0021) 릴리스(태그) 전에는 Golden Dataset 반복 평가 리포트를 남기며 목표
미달이면 릴리스를 진행하지 않는다. 미달 시 rubric/prompt/Golden Case를 재고정해 다시 측정하며,
목표치는 낮추지 않는다(ADR-0003의 Anchor 전환은 ADR-0024로 폐기). 세 관점(`IAC`,
`AWS_ACTUAL`, `DRIFT`) 중 하나라도 Golden Case가 없어 측정하지 못한 리포트는 Gate 통과 근거로 쓰지
않는다. ADR-0022에 따라 live release report는 customer runtime에서 Post-Deploy 18 Case를 5회 반복하고,
IAC/AWS_ACTUAL 60회 Bedrock 결과와 같은 run에서 Code로 파생한 DRIFT 30개를 검증한다. Private
observation은 고객 경계에 두고 공개 release evidence에는 aggregate와 digest만 남긴다.

## Component areas and repository boundaries

팀 프로젝트 기간의 역할 구분(A–D)을 구성 요소 영역 이름으로 유지한다. 1인 운영이므로 Owner 검토 절차는 없다([DEC-0028](DECISIONS.md#dec-0028)).

| Area | Primary responsibility | Main areas |
| --- | --- | --- |
| **A — Platform/Backend** | 플랫폼 기반, 사용자, API와 durable workflow state | Cognito, API Gateway, 기능별 Lambda, Remediation policy 호출, Job/Outbox/Queue/revision, Exception/Approval/Audit, 공통 Storage, Frontend Skeleton |
| **B — Policy/Governance Boundary** | AI 평가와 remediation 허용 범위의 정책 Boundary 제공 | 지원 문서 형식, Policy Source lifecycle, Rule Registry/Profile/Context, Remediation eligibility/exception/manual-review 판정 |
| **C — AI Evaluation & Agent Orchestration** | Assessment/Remediation Agent와 평가 품질·evidence orchestration | Assessment Graph/Worker, Remediation Context/Worker, AI Evaluator, Evidence/Severity/Score, Deployment Readiness, Assessment UI |
| **D — Integration & Deployment Execution** | 결정적 외부 실행 adapter와 Deployment Worker | GitHub/AWS Tool, injected Patch/Sync port, Branch/Commit/PR, Terraform Plan/Apply, Deployment Worker, Post-Deploy read |
| **Shared** | 여러 영역의 호환성과 릴리스 품질 유지 | Contracts, Integration Test, C4/ADR, E2E |

- 영역 경계를 넘는 API·Schema 변경은 Contract(`packages/contracts/`)와 Contract Test를 같은 변경에서 갱신한다.
- 구현체가 없지만 Contract가 확정된 의존성은 Fixture/Mock으로 먼저 개발할 수 있다.
- `fixtures/rules/`는 개발 seed이자 bootstrap 입력이다. Runtime의 정본은 고객 partition의 승인된
  Rule이며(ADR-0023), live Worker는 커밋된 Registry를 읽지 않는다. synthetic fixture 경로만 기존 fixture
  방식을 유지한다.

## Data model

Operational and domain metadata uses DynamoDB while large immutable artifacts use S3. The table strategy, access patterns, PK/SK, GSI, TTL, tenant isolation, and S3 reference contract are defined in `docs/design/DATABASE.md`.

## Decision records

장기 영향을 주는 선택은 `docs/adr/`에 ADR로 두고, 결정 목록·상태·대체 관계는
[DECISIONS.md](DECISIONS.md)에서 관리한다.
