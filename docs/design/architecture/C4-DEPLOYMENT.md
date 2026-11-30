# C4 Deployment

어느 스택과 IAM Role로 무엇이 배포되고, 인증·비밀값·감사·관측이 어디에 연결되는지 두 장으로 그린다. 데이터 접근(어떤 Role이 DynamoDB·S3·Bedrock을 쓰는지)은 [DESIGN Closed-loop flow](../../DESIGN.md#closed-loop-flow)와 [DATABASE](../DATABASE.md#runtime-access-by-role), 구성 요소 간 호출은 [README 구조 그림](../../../README.md#아키텍처-개요)이 맡는다.

현재 sandbox는 개인 계정 하나(`us-east-1`)에 플랫폼과 고객 workload를 함께 둔다([DEC-0030](../../DECISIONS.md#dec-0030)). 운영에서는 고객 쪽 스택(`*-workload-onboarding`, `*-workload-policy`, 그림의 `*-workload-*`)이 고객 계정에 배포된다. 스택 이름은 `scripts/sandbox-bootstrap.sh`의 `${PROJECT_NAME}-${PLATFORM_ENVIRONMENT}-*` 규칙을 따른다. `◇ planned`는 목표 구조에 있지만 아직 배포되지 않은 연결이다.

## 1. 배포 경로: 누가 무엇을 바꿀 수 있나

```mermaid
flowchart TB
    classDef role fill:#FFF7ED,stroke:#C2410C,color:#1F2937
    classDef store fill:#EFF6FF,stroke:#2563EB,color:#1F2937
    classDef ext fill:#F3F4F6,stroke:#4B5563,color:#1F2937

    SVC["GOVLENS-SERVICE repo<br/>Environment platform-artifact · platform-deploy<br/>사람 승인 필요"]:::ext
    CUS["GOVLENS-CUSTOMER repo<br/>Environment workload-*<br/>terraform-plan / apply workflow"]:::ext
    OIDC["GitHub OIDC provider<br/>계정 공용, 재사용"]
    SVC -- OIDC --> OIDC
    CUS -- OIDC --> OIDC

    subgraph BOOT["stack *-bootstrap"]
        DEPLOYR["GitHub deploy Role"]:::role
        CFNR["CloudFormation execution Role"]:::role
        CODE[("Lambda code bucket")]:::store
        DEPLOYR -- 코드 업로드 --> CODE
        DEPLOYR -- 배포 요청 --> CFNR
    end
    OIDC --> DEPLOYR
    CFNR -- 생성 · 갱신 --> FND["stack *-foundation<br/>플랫폼 전체 (아래 2번 그림)"]

    subgraph ONB["stacks *-workload-*"]
        PLANR["terraform-plan Role"]:::role
        APPLYR["terraform-apply Role"]:::role
        STATE[("Terraform state bucket · lock table")]:::store
        PLANR --> STATE
        APPLYR --> STATE
    end
    OIDC --> PLANR
    OIDC --> APPLYR
    APPLYR == "승인된 apply · Workload의 유일한 쓰기" ==> WL["Customer workload<br/>EC2 · RDS · ALB · S3"]:::ext
```

- 플랫폼은 GOVLENS-SERVICE의 `platform-*` Environment 승인 → OIDC → deploy Role → CloudFormation execution Role 경로로만 바뀐다.
- 고객 workload는 GOVLENS-CUSTOMER의 `workload-*` Environment에서 도는 apply workflow(terraform-apply Role)만 바꾼다. 플랫폼 Worker는 이 Role을 직접 쓰지 않고 workflow를 dispatch한다.
- sandbox의 OIDC provider는 다른 개인 프로젝트의 Terraform이 관리한다. 그 프로젝트를 destroy하기 전에 provider를 그쪽 state에서 빼야 한다([2026-11-27 worklog](../../worklogs/2026-11-27.md)).

## 2. 런타임 보안: 인증 · 비밀값 · 고객 접근 · 감사 · 관측

```mermaid
flowchart TB
    classDef role fill:#FFF7ED,stroke:#C2410C,color:#1F2937
    classDef sec fill:#FEF2F2,stroke:#DC2626,color:#1F2937
    classDef ops fill:#FDF2F8,stroke:#DB2777,color:#1F2937
    classDef store fill:#EFF6FF,stroke:#2563EB,color:#1F2937
    classDef ext fill:#F3F4F6,stroke:#4B5563,color:#1F2937

    SPA["React SPA"]:::ext -- 로그인 --> COG["Cognito User Pool"]
    COG -- 토큰 발급 시 호출 --> PRE["Pre-Token Lambda<br/>저장된 customer_id를 access token에 넣음"]
    SPA -- JWT --> APIGW["API Gateway<br/>JWT authorizer"]
    APIGW --> L["플랫폼 Lambda<br/>IAM Role 3개 (아래 표)"]:::role

    L -- "GitHub 호출 전에 읽음" --> GHSEC["Secrets Manager<br/>GitHub App 키<br/>스택 밖에서 생성"]:::sec
    L -- "Assessment가 읽음" --> EXT["Secrets Manager<br/>read Role External ID<br/>workload-onboarding이 생성"]:::sec
    L -- "AssumeRole + External ID" --> READR["customer-read Role<br/>Describe / Get만"]:::role
    READR -- 읽기 전용 --> WL["Customer workload"]:::ext

    L -- 로그 --> CW["CloudWatch<br/>Lambda 로그 · Policy Authoring DLQ 알람<br/>◇ 지표 · 추적 · 나머지 알람"]:::ops
    L -- 읽기 · 쓰기 --> ART[("S3 Artifact bucket")]:::store
    ART -- "객체 읽기 · 쓰기 기록" --> TRAIL["CloudTrail"]:::ops
    TRAIL --> AUD[("Audit log bucket<br/>log file validation")]:::store
    GA["GitHub Actions apply"]:::ext -. "◇ planned: 완료 Event" .-> EVR["EventBridge rule<br/>→ Apply Completion"]
```

플랫폼 Lambda와 IAM Role (`platform-foundation.yaml`). 같은 Role 안에서 더 좁은 접근은 코드 경계다.

| IAM Role | Lambda | 비밀값 · 고객 접근 |
| --- | --- | --- |
| `ApiRuntimeRole` | API(Domain API + Parent Router), Outbox Sweeper, Apply Completion | GitHub App 키(Domain API의 commit 확인) |
| `PolicyAuthoringRuntimeRole` | Policy Authoring Worker | 없음 |
| `WorkflowRuntimeRole` | Assessment · Remediation · Deployment Worker | GitHub App 키, read Role External ID, customer-read Role AssumeRole |
| `PreTokenGenerationRole` | Pre-Token Lambda | 없음(로그만) |

- Worker가 고객 계정에 닿는 방법은 customer-read Role AssumeRole 하나이고, trust에 External ID가 필요하다.
- CloudTrail은 Artifact 버킷의 객체 단위 읽기·쓰기를 별도 감사 버킷에 남긴다. 감사 기록에는 객체 key가 남으므로 key에 비밀값·정책 원문·prompt를 넣지 않는다([DATABASE](../DATABASE.md#security-and-tenant-isolation)).
- CloudWatch는 Lambda 로그와 Policy Authoring DLQ 알람 하나가 현재 구현의 전부다. 나머지 알람·지표·추적은 O-01–O-05다.
- Frontend 호스팅(`frontend-spa.yaml`, S3 + CloudFront)과 데모 영상(`demo-video-vod.yaml`) 스택은 sandbox bootstrap 순서에 없어 생략했다.
