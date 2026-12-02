# Govlens 결정 목록

중요 결정의 상태·ADR 링크와 짧은 결정을 관리한다. ADR 번호는 DEC 번호를 따른다(`DEC-0024` ↔ `ADR-0024`).

상태가 따로 적히지 않은 ADR(0001–0017, 0024, 0026)은 팀 프로젝트 기간에 채택돼 구현에 반영된 결정이므로 `Accepted`로 본다. 이후 대체된 결정은 아래 표의 상태를 따른다.

## 중요 결정 · ADR 목록

| 결정 ID | 결정 | 상태 | ADR | 대체 관계 |
| --- | --- | --- | --- | --- |
| `DEC-0001` | Repository and delivery workflow | Partially Superseded | [ADR-0001](adr/ADR-0001-repository-and-delivery.md) | 브랜치·진행 관리 부분 → DEC-0028 |
| `DEC-0002` | AI evaluation boundary | Accepted | [ADR-0002](adr/ADR-0002-ai-evaluation-boundary.md) | — |
| `DEC-0003` | Continuous scoring with reliability-triggered anchors | Superseded | [ADR-0003](adr/ADR-0003-scoring-reliability.md) | 연속 점수·Anchor 전환 → DEC-0024 (2026-09-05) |
| `DEC-0004` | Policy knowledge architecture without RAG | Accepted | [ADR-0004](adr/ADR-0004-policy-knowledge-architecture.md) | — |
| `DEC-0005` | Serverless workflow execution | Partially Superseded | [ADR-0005](adr/ADR-0005-serverless-workflow-execution.md) | Worker의 LangGraph subgraph 부분 → DEC-0029 |
| `DEC-0006` | Persistence and artifact storage boundary | Accepted | [ADR-0006](adr/ADR-0006-persistence-and-artifact-storage.md) | — |
| `DEC-0007` | Approved deployment boundary | Accepted | [ADR-0007](adr/ADR-0007-approved-deployment-boundary.md) | — |
| `DEC-0008` | Customer deployment topology | Accepted | [ADR-0008](adr/ADR-0008-customer-deployment-topology.md) | — |
| `DEC-0009` | M0 contract fixtures and deployment binding | Accepted | [ADR-0009](adr/ADR-0009-m0-contract-fixtures.md) | — |
| `DEC-0010` | M0 platform foundation and Job ownership | Accepted | [ADR-0010](adr/ADR-0010-m0-platform-foundation.md) | — |
| `DEC-0011` | IaC·Actual 상태·Drift 평가 관점 분리 | Accepted | [ADR-0011](adr/ADR-0011-iac-actual-drift-assessment.md) | — |
| `DEC-0012` | Natural-language orchestration and role-specific model profiles | Partially Superseded | [ADR-0012](adr/ADR-0012-natural-language-orchestration-and-model-profiles.md) | "LangGraph Subgraph/Parent" 실행 엔진 표현 → DEC-0029(Worker), DEC-0035(Parent) |
| `DEC-0013` | SQS-resumable Worker execution | Accepted | [ADR-0013](adr/ADR-0013-sqs-resumable-worker-execution.md) | — |
| `DEC-0014` | Artifact access audit and tenant runtime isolation | Accepted | [ADR-0014](adr/ADR-0014-artifact-audit-and-tenant-isolation.md) | — |
| `DEC-0015` | Customer policy ingestion and approval boundary | Accepted | [ADR-0015](adr/ADR-0015-customer-policy-ingestion.md) | — |
| `DEC-0016` | C derives M1 Findings and Readiness from immutable evaluation results | Accepted | [ADR-0016](adr/ADR-0016-m1-finding-readiness-projection.md) | — |
| `DEC-0017` | B decides what may be remediated automatically, and what a human must judge | Accepted | [ADR-0017](adr/ADR-0017-remediation-scope-and-exceptions.md) | — |
| `DEC-0018` | Remediation 정책 판정 소비와 C-owned Worker 오케스트레이션 | Accepted | [ADR-0018](adr/ADR-0018-remediation-consumption-contract.md) | — |
| `DEC-0019` | 승인 배포 실행 경계 (plan/apply 재현성과 트리거 소유권) | Partially Superseded | [ADR-0019](adr/ADR-0019-approved-deployment-execution-boundary.md) | §6 GitHub App 권한 목록 → DEC-0032 |
| `DEC-0020` | Post-Deploy Verification과 before/after 비교 경계 | Accepted | [ADR-0020](adr/ADR-0020-post-deploy-verification-and-comparison.md) | — |
| `DEC-0021` | Demo와 Release readiness gate | Accepted | [ADR-0021](adr/ADR-0021-demo-and-release-readiness-gate.md) | — |
| `DEC-0022` | M4 Golden customer-runtime observation handoff | Accepted | [ADR-0022](adr/ADR-0022-m4-golden-customer-runtime-observations.md) | — |
| `DEC-0023` | 정책 문서에서 승인된 Rule까지의 Authoring 경계 | Partially Superseded | [ADR-0023](adr/ADR-0023-policy-to-rule-authoring.md) | §2–3 INITIAL 리터럴 판정 → DEC-0037 |
| `DEC-0024` | 사실·해석·모름 — 평가 경계를 의미로 긋는다 | Partially Superseded | [ADR-0024](adr/ADR-0024-scoring-boundary-by-meaning.md) | §E INITIAL 리터럴 판정 → DEC-0037 |
| `DEC-0025` | 추출하지 못한 단위는 보이는 미완료로 남는다 | Rejected (철회 2026-09-05) | [ADR-0025](adr/ADR-0025-visible-incompleteness-in-authoring.md) | — |
| `DEC-0026` | ISMS-P는 고객이 올리지 않는다 — 운영자 기준선으로 게시한다 | Accepted | [ADR-0026](adr/ADR-0026-isms-p-as-operator-baseline.md) | 자동 판정 범위·`NOT_YET_SUPPORTED` 목록 → DEC-0036 보완 |
| `DEC-0027` | 평가 대상 revision은 배포 시점의 고정 commit이 아니라 branch HEAD를 따른다 | Accepted | [ADR-0027](adr/ADR-0027-assessment-revision-follows-branch-head.md) | — |
| `DEC-0032` | GitHub App 권한·용도별 token 발급과 External ID는 플랫폼이 소유 | Partially Superseded | [ADR-0028](adr/ADR-0028-github-app-scope-and-external-id-ownership.md) | DEC-0019 §6의 App 권한 목록 대체. External ID 소유(결정 4) → DEC-0034 |
| `DEC-0034` | 고객 계정 배포형에서는 read Role에 External ID를 두지 않는다 | Accepted | [ADR-0029](adr/ADR-0029-no-external-id-in-customer-deployed-platform.md) | DEC-0032 결정 4 대체 |
| `DEC-0036` | ISMS-P의 기술 통제 MANUAL 항목은 Catalog 확장(RDS·계정 단위 통제)으로 자동 판정한다 | Accepted | [ADR-0030](adr/ADR-0030-account-level-technical-controls.md) | DEC-0026 §6·§7 보완 |
| `DEC-0037` | INITIAL Terraform 리터럴은 Catalog 술어로 판정 | Accepted | [ADR-0031](adr/ADR-0031-initial-assessment-static-terraform.md) | DEC-0023 §2–3·DEC-0024 §E의 INITIAL 정적 리터럴 범위 대체 |

상태 값: `Proposed`, `Accepted`, `Partially Superseded`, `Superseded`, `Rejected`.

## 짧은 결정

각 항목은 결정일·상태와 결정·핵심 이유를 1~2줄로 남긴다.

<a id="dec-0028"></a>
### DEC-0028 · 개인 프로젝트 전환: `main` + 작업 브랜치 PR

- 결정일: 2026-11-23 · 상태: Accepted · 대체: DEC-0001(ADR-0001)의 브랜치·진행 관리 부분
- 결정·이유: 혼자 운영하므로 `dev` 통합 브랜치와 Owner 승인·`.ai/` 규칙을 없애고, `type/kebab-case` 작업 브랜치에서 `main`으로 PR을 열어 CI 통과 후 병합한다. 진행 관리는 `docs/TASKS.md`·`docs/PROGRESS.md`로 옮긴다. Monorepo + 별도 Customer IaC Repository 구조는 유지한다.

<a id="dec-0029"></a>
### DEC-0029 · Worker는 LangGraph 없이 일반 Python으로 유지한다

- 결정일: 2026-11-23 · 상태: Partially Superseded("LangGraph는 Parent에만 쓴다" → DEC-0035) · 대체: DEC-0005(ADR-0005)의 "Worker = LangGraph subgraph" 부분 · 검토: [제안서](proposals/LANGGRAPH-REMEDIATION-WORKER.md)
- 결정·이유: LangGraph는 자연어 진입점인 Parent Orchestrator에만 쓴다. Assessment·Remediation·Deployment Worker는 SQS + DynamoDB checkpoint의 일반 Python(ADR-0013)으로 둔다. Remediation의 생성·검증·재요청 반복은 이미 코드에 있고 검증 단계를 늘릴 계획이 없어, 옮겨도 동작 이득 없이 의존성·Layer 크기만 늘기 때문이다.

<a id="dec-0030"></a>
### DEC-0030 · 개인 sandbox는 단일 AWS 계정, Foundation 유지·고객 workload는 매일 삭제

- 결정일: 2026-11-23 · 상태: Accepted
- 결정·이유: 비용 때문에 플랫폼(bootstrap·Foundation)과 고객 쪽(onboarding·workload)을 개인 AWS 계정 하나에 둔다(팀 기간 sandbox와 같은 구성, 이전 팀 계정은 쓰지 않는다). Foundation은 유휴 비용이 거의 없고 이름 고정 `Retain` 리소스(DynamoDB·S3·Cognito·CloudTrail) 때문에 재생성이 실패하므로 유지하고, 비용이 드는 customer-demo workload(EC2·RDS·ALB)만 작업일마다 `terraform apply`/`destroy`한다. 계정 정리 가능성에 대비해 고객 배포 경로(`m1-customer-bootstrap` → Foundation → 고객 onboarding)를 그대로 재실행하는 bootstrap을 두고, 모든 리소스에 공통 태그 `Owner`·`Project`·`Layer`(`bootstrap`|`foundation`|`customer-onboarding`|`customer-workload`)를 붙인다. 계정 ID·`Owner` 값은 공개 저장소에 두지 않고 배포 파라미터·GitHub Variable로 주입한다. 계정 정리로 Foundation의 Retain 리소스가 남으면 sandbox에서는 확인 후 삭제하고 재배포한다(데이터 손실 수용, 고객 환경은 CloudFormation import로 복구).

<a id="dec-0031"></a>
### DEC-0031 · 배포 이름은 `platform`(Govlens 서비스)과 `workload`(평가 대상)로 나누고 마일스톤 번호를 뺀다

- 결정일: 2026-11-27 · 상태: Accepted · 대체: DEC-0030의 Layer 태그 값 `customer-onboarding`·`customer-workload` → `workload-onboarding`·`workload`
- 결정·이유: `customer`가 제품 도메인의 Customer(Govlens를 배포해 쓰는 회사)와 평가 대상 workload를 함께 가리키고, 팀 기간 마일스톤 번호(`m0`·`m1`·`m4`)가 이름에 남아 단일 계정 운영에서 무엇이 서비스이고 무엇이 평가 대상인지 읽기 어려웠다. 아직 배포된 리소스·GitHub 설정이 없어 지금 바꾸는 비용이 가장 적다. 서비스 배포 Environment `customer-sandbox-artifact`·`customer-sandbox-deploy` → `platform-artifact`·`platform-deploy`, workload Environment `customer-terraform-plan`·`customer-terraform-apply` → `workload-plan`·`workload-apply`, 템플릿 `m1-customer-bootstrap`·`m0-foundation`·`customer-onboarding` → `platform-bootstrap`·`platform-foundation`·`workload-onboarding`, 배포 변수 `M1_ASSESSMENT_*` → `ASSESSMENT_*`. 제품 도메인의 Customer, 저장소 이름, ADR·archive·worklog 등 기록 본문, 평가 기록과 연결된 버전 ID(모델 profile·rubric·Golden Case ID)는 바꾸지 않는다. 내부 코드·fixture·테스트 이름의 마일스톤 번호도 같은 원칙으로 뺀다.

<a id="dec-0033"></a>
### DEC-0033 · 사용자별 Policy Profile 지정을 없애고, 평가할 때 게시된 Profile을 고른다

- 결정일: 2026-11-30 · 상태: Accepted
- 결정·이유: Admin이 사용자마다 Profile을 지정해 Cognito `profile` 속성에 두던 기능(`POST /admin/users/profile`)을 없앤다. 서버는 평가 요청 때 그 지정을 확인하지 않아 화면 필터일 뿐이었고, PRD·ADR-0023의 "평가마다 게시된 Profile을 고른다"에 없는 팀 기간 데모 기능이면서 관리 화면·token·재로그인 흐름의 복잡도와 사용자가 자기 속성을 고칠 수 있는 표면을 만들었다. `Admin`·`User` 역할은 승인 경계 때문에 유지하고, `User`도 `GET /policy-profiles`로 게시된 Profile을 조회해 고른다. 같은 변경에서 앱 클라이언트 쓰기 속성을 `email`로 좁히고(`custom:customer_id` 보호) 자가 가입을 끈다. 고객사마다 자기 계정에 설치하므로 사용자는 한 고객사의 직원이고, 운영은 당분간 Admin 계정만 둔다.

<a id="dec-0035"></a>
### DEC-0035 · Parent Orchestrator도 LangGraph 없이 일반 Python으로 두고 LangGraph Layer를 없앤다

- 결정일: 2026-12-01 · 상태: Accepted · 대체: DEC-0029의 "LangGraph는 Parent에만 쓴다", DEC-0012(ADR-0012)의 LangGraph 실행 엔진 표현
- 결정·이유: `POST /orchestrate`는 `ParentOrchestrator`를 직접 호출하고, LangGraph `StateGraph` 래퍼(`agent/graphs/parent_graph.py`)는 테스트만 import했다. 그런데도 LangGraph Layer가 Lambda 4개에 붙어 배포마다 빌드·업로드·승인 대상이 됐다. 노드 둘짜리 분기라 그래프 엔진의 이득이 없어 래퍼·Layer·빌드 스크립트·Foundation 파라미터를 지운다. 자연어 진입점이 Job을 만들지 않고 제안만 한다는 ADR-0012의 경계와 역할별 Model Profile은 그대로다. 당시 런타임 의존성은 표준 라이브러리와 Lambda가 제공하는 boto3였다. INITIAL HCL 파서 추가는 DEC-0037을 따른다.

<a id="dec-0038"></a>
### DEC-0038 · 승인된 리소스가 AWS에 없으면 실제 상태는 미판정, IaC 대비는 불일치로 남긴다
- 결정일: 2026-12-01 · 상태: Accepted · 보완: DEC-0024(ADR-0024 "모름") · 관련: V-15
- 결정·이유: Actual read가 `AwsResourceNotFoundError`를 내면 평가를 실패시키지 않는다. AWS_ACTUAL은 모델 호출 없이 `INSUFFICIENT_EVIDENCE`(`decided_by=CODE`, 근거 `#resource-not-found`)로 남기고, IaC가 선언한 리소스가 AWS에 없다는 사실은 DRIFT가 `FAIL`로 보고한다. 오류로 올리면 SQS 재시도 후 DLQ로 가 결과가 없고, 평가에서 조용히 빼면 미배포 사실이 사라진다.

<a id="dec-0039"></a>
### DEC-0039 · Worker는 배달 횟수로 실패를 끝맺고, DLQ는 기록조차 못 한 message만 받는다
- 결정일: 2026-12-02 · 상태: Accepted · 보완: ADR-0013(세 번 시도 뒤 `FAILED` Job) · 관련: V-17
- 결정·이유: Worker가 SQS `ApproximateReceiveCount`를 보고 세 번째 시도의 실패를 `FAILED`로 기록하고, 네 번째 배달(세 번째 시도 중 Lambda가 죽은 경우)은 일하지 않고 `RETRIES_EXHAUSTED`만 기록한다. 그래서 `maxReceiveCount`는 4다. DLQ 소비 Lambda는 Lambda가 늘고 DLQ가 비어 보관·알람 역할을 잃어서, 알람 트리거 방식은 알람에 작업 번호가 없고 상태 변화 때 한 번만 울려서 택하지 않았다. Lambda timeout 15분·SQS 가시성 16분은 그대로 둔다(정책 추출이 50KB 문서에 5분 걸린다).

<a id="dec-0040"></a>
### DEC-0040 · main 병합이 플랫폼 Foundation 배포를 자동으로 시작하고, AWS 반영은 두 승인으로 남긴다
- 결정일: 2026-12-02 · 상태: Accepted(사용자 결정) · 보완: RUNBOOK §4·§7의 수동 dispatch · 관련: D-07
- 결정·이유: Lambda 코드·Foundation 템플릿·배포 절차가 바뀐 병합이면 `deploy-on-main.yml`이 같은 배포 workflow를 재사용해 시작한다. 시작만 자동이고 artifact 고정·해시 기록과 `platform-artifact`·`platform-deploy` 승인은 그대로라 "검토한 commit만, 사람이 확인하고 반영"이 유지된다. 서버리스 CloudFormation이라 Kubernetes GitOps 도구(ArgoCD)는 쓰지 않는다. bootstrap 스택과 콘솔(SPA)은 계속 수동이다.

## 기록·변경 규칙

- 사용자와의 핵심 약속, 되돌리기 큰 비용이 드는 선택, 보안·데이터 경계, 결론만으로는 오해하기 쉬운 중요한 절충은 ADR로 남긴다. 여러 구성 요소에 영향을 주거나 논의가 길었다는 사실만으로 ADR을 만들지 않는다.
- 기존 방향 안의 세부 방식이며 변경 시 데이터 이전·사용자 약속 변경이 필요 없고 결정과 이유를 두 문장으로 설명할 수 있으면 이 파일에 짧게 남긴다. 현행 제품 정책의 상세는 PRD, 구현 계약의 상세는 DESIGN 또는 관련 상세 설계로 연결한다.
- 짧은 결정은 ID·결정일·상태와 결정·핵심 이유를 1~2줄로 기록한다. 승인 대화 전문·대안별 분석·영향·검증 현황을 항목마다 반복하지 않는다. 영향이 커지면 ADR로 옮겨 링크를 남긴다.
- ADR이 있는 결정은 목록에 ID·제목·상태·ADR 링크·대체 관계만 관리하고 결론 식별에 필요한 요약만 허용한다. 같은 결정을 별도 본문에 장문으로 다시 기록하지 않는다. ADR로 이관한 기존 본문 앵커는 짧은 링크로 보존한다.
- ADR에는 결정 당시 배경·선택·이유·대안·절충과 승인 범위를 식별하는 핵심 조건을 남긴다. 전체 제품 정책·API/DB 명세·작업 수용 기준을 복사하거나 최신 검증 결과를 계속 누적하지 않는다. 검증 항목·재검토 조건은 결정의 위험을 설명하는 범위에 두고 실제 결과는 worklog로 연결한다.
- 승인 후 구현 진척만으로 과거 ADR의 판단·대안·당시 미확인 사실을 다시 쓰지 않는다. 후속 결정과 대체 범위를 연결하고 상태를 갱신한다. 오탈자·잘못된 링크 수정과 의미를 보존하는 문서 이관은 정책 변경과 구분한다.
- 중요한 새 결정·기존 결정 변경은 대안과 영향을 논의하고 명시적 동의 후 Accepted로 기록한다. 미확정안은 `docs/proposals/`에 둔다. 정책 변경 시 이전/후속 결정과 상태를 연결하고 영향받는 기준 문서를 갱신한다.
- 문서 축약·이관은 정책 대체와 구분한다. ID·상태·대체 관계와 중요한 위험 수용 근거를 보존하고 기존 링크를 새 위치로 연결한다.

새 ADR은 결정일·상태·동의 근거, 배경, 결정과 이유, 핵심 대안·단점, 미검증 가정·재검토 조건, 대체 관계를 필요한 만큼 작성한다. 비용·일정·사용자 경험·데이터·운영 영향은 실제로 관련 있는 내용만 적는다.
