# RUNBOOK — 고객 계정 배포

Govlens를 고객 AWS 계정에 설치하고 첫 Terraform workload를 연결해 평가·조치·배포 폐루프를 한 바퀴 돌리기까지의 절차다. 고객사에 넘기는 요청 문서이자 운영자가 따라 하는 절차서이며, 배포 관련 절차는 이 파일 하나에만 둔다.

- **Govlens는 고객 계정 배포형이다**([PRD](PRD.md), README "Customer-Deployed"). 다른 회사 계정에서 돌리는 서비스가 아니다. 아래 1–4단계를 모두 고객사가 자기 AWS 계정과 GitHub에서 실행한다.
- **역할 두 개.** *플랫폼 관리자*는 Govlens 플랫폼을 설치·운영하는 팀이고, *workload 소유자*는 평가받을 Terraform workload를 가진 팀이다. 보통 같은 고객사 안의 두 역할이며 한 사람이 둘 다 맡을 수 있다.
- **계정 구성.** 플랫폼과 workload를 한 AWS 계정에 둘 수도, 고객사의 서로 다른 계정에 나눌 수도 있다. 다른 부분은 해당 절에 적었다. 운영 계정에 처음 연결하지 않는다. 첫 연습은 운영과 분리된 sandbox 계정에서 한다.
- **저장소에 넣지 않는 값.** 계정 ID, Role ARN, state 버킷 이름, GitHub App 자격, External ID, Terraform 변수, 정책 원문, Terraform state는 어느 저장소에도 커밋하지 않는다. GitHub Environment 변수·Secret과 Secrets Manager에만 둔다.

## 0. 전체 순서

![배포 경로: GitHub Environment 승인 → OIDC → IAM Role → 스택](design/architecture/deployment-path.svg)

그림은 `scripts/generate_deployment_diagrams.py`로 생성하며, 커밋본이 생성 결과와 다르면 `tests/unit/test_architecture_diagram.py`가 실패한다. 사람 모양 표식은 GitHub Environment의 required reviewers다.

- **계정 수.** 실제 고객 배포 기준으로 그렸다. GitHub는 고객 조직 1개(저장소 2개: 플랫폼·workload, Govlens App 1개, 사람 2명 이상), AWS는 계정 2개(A 플랫폼, B workload)다. workload가 늘면 B를 workload마다 새로 두거나 하나를 같이 쓰며, A와 B를 한 계정으로 합쳐도 된다. 개인 sandbox는 A = B 한 계정, GitHub 개인 계정 하나로 돌린다([DEC-0030](DECISIONS.md#dec-0030)).
- GitHub OIDC provider는 계정 단위라 GitHub Actions가 배포하는 A와 B에 각각 있어야 한다. 계정을 넘는 연결은 두 가지뿐이다. A의 Worker가 B의 customer-read Role을 External ID와 함께 AssumeRole하는 읽기 경로, 그리고 A의 Secret에 있는 External ID 값을 한 번 넘겨받아 B의 onboarding 스택 파라미터로 넣는 것이다.
- 번호 1–3은 `scripts/sandbox-bootstrap.sh`의 `platform`·`foundation`·`customer` 단계이고, 4는 고객 Terraform의 승인된 apply가 만드는 실제 리소스다. 3 onboarding은 Terraform이 돌기 위한 준비물(state·Role)이고 workload 자체가 아니다.
- 플랫폼은 플랫폼 저장소의 `platform-*` Environment 승인 → OIDC → deploy Role → CloudFormation execution Role 경로로만 바뀐다.
- workload는 workload 저장소의 `workload-*` Environment에서 도는 apply workflow(terraform-apply Role)로만 바뀐다. 플랫폼 Worker는 이 Role을 쓰지 않고 workflow를 dispatch한다.
- Govlens GitHub App은 workload 저장소에만 설치하며 Contents·Pull requests·Actions write를 갖고 Workflows 권한은 없다. customer-read Role은 플랫폼 Worker Role만 믿고, 그 trust의 External ID는 플랫폼이 저장소마다 만든 Secret 값을 onboarding 스택 파라미터로 받은 것이다([ADR-0028](adr/ADR-0028-github-app-scope-and-external-id-ownership.md)).

그림의 번호는 만드는 것의 순서이고, 실제 작업은 아래 순서로 한다. foundation은 두 번 배포한다. onboarding에는 foundation의 Worker Role이 이미 있어야 하고, `live` 모드 foundation에는 onboarding이 만든 read Role ARN이 들어가야 하기 때문이다.

| 순서 | 절 | 담당 | 하는 일 | 사용하는 자격 증명 |
| --- | --- | --- | --- | --- |
| 1 | [§3](#3-bootstrap) | 플랫폼 관리자 | bootstrap 스택: 배포 Role, CloudFormation 실행 Role, Lambda 코드 버킷 | 관리자 로컬 AWS 자격 증명 |
| 2 | [§4](#4-foundation-첫-배포-fixture) | 플랫폼 관리자 | foundation을 `fixture` 모드로 배포 → Worker Role 생성 | GitHub OIDC → deploy Role |
| 3 | [§5](#5-github-app과-external-id) | 플랫폼 관리자 | GitHub App 등록·자격 Secret, workload별 External ID Secret | 관리자 로컬 AWS 자격 증명 |
| 4 | [§6](#6-workload-onboarding) | workload 소유자 | state backend, Plan/Apply Role, read Role, GitHub Environment, 저장소 초기화, App 설치 | workload 계정 관리자 로컬 AWS 자격 증명 |
| 5 | [§7](#7-foundation-재배포-live) | 플랫폼 관리자 | 대상 설정을 넣고 foundation을 `live` 모드로 재배포 | GitHub OIDC → deploy Role |
| 6 | [§8](#8-정책-카탈로그와-사용자) | 플랫폼 관리자 | 정책 카탈로그 게시, Cognito 사용자, 콘솔 | 별도 승인 신원, 관리자 자격 증명 |
| 7 | [§9](#9-첫-workload-배포와-e2e-확인) | 둘 다 | plan smoke, 안전한 첫 리소스, 평가 E2E | GitHub OIDC → Plan/Apply Role |

단일 계정 sandbox에서는 1·2·4를 스크립트로 다시 실행할 수 있다([§10](#10-단일-계정-sandbox-단축-경로)).

## 1. 고객사가 준비할 것

AWS 계정과 GitHub 계정 외에 아래가 필요하다. 하나라도 없으면 해당 단계에서 멈춘다.

| 항목 | 준비 내용 | 확인 기준 |
| --- | --- | --- |
| AWS 계정 | 플랫폼 계정과 workload sandbox 계정(같아도 됨), 각 책임자 | workload 계정은 운영과 분리되고 테스트 리소스 생성이 승인됐다. |
| AWS 관리자 자격 증명 | CloudFormation·IAM(Role·OIDC provider)·S3·DynamoDB·Secrets Manager를 만들 수 있는 관리자 | bootstrap·onboarding·Secret 생성에만 쓰고 GitHub이나 플랫폼에 넘기지 않는다. |
| 리전 | `us-east-1` | 승인된 Model Profile(`fixtures/m1/*_model_profile.json`)의 리전과 같아야 한다. |
| Bedrock 모델 사용 | 플랫폼 계정 `us-east-1`에서 Amazon Nova Lite, Anthropic Claude Sonnet 4.5 사용 가능 | Anthropic 모델은 계정별 최초 사용 신청이 필요할 수 있다. |
| GitHub 조직과 플랜 | 두 저장소를 private으로 두고 Environment required reviewers를 쓸 수 있는 플랜(Team 이상) | 무료 플랜은 public 저장소에서만 required reviewers를 지원한다. public은 고객 식별자·자격·정책·state가 전혀 없는 일회성 테스트에만 허용한다. |
| 플랫폼 저장소 | Govlens 코드(GOVLENS-SERVICE)를 고객 GitHub에 복제한 저장소 | 플랫폼 배포 workflow가 여기서 돈다. bootstrap의 OIDC trust가 이 저장소 subject에 묶인다. |
| workload 저장소 | 비어 있는 private Terraform 저장소와 기본 브랜치 이름 | 고객사가 관리 권한과 브랜치 보호를 가진다. |
| 리뷰어 | 플랫폼 배포 승인자, Terraform·보안 리뷰어 | apply는 workflow를 실행한 사람이 아닌 리뷰어 한 명 이상이 승인한다. GitHub 사용자가 최소 두 명 필요하다. |
| workload 권한 정책 | Plan·Apply Role에 붙일 관리형 정책을 workload 소유자가 직접 작성([§6.3](#63-workload-권한-정책)) | Plan은 `Describe*`/`Get*`/`List*`만. Apply는 관리하는 서비스만. `AdministratorAccess`·와일드카드 쓰기 금지. |
| 보호된 전달 경로 | External ID 값과 계정 ID·ARN을 주고받을 승인된 경로 | 저장소 이슈·PR 본문·채팅 기록이 아니다. |
| 사내 정책 문서 | 평가 기준으로 쓸 사내 보안 정책(허용 형식: [POLICY_INGESTION](design/POLICY_INGESTION.md)) | ISMS-P 기준선은 플랫폼이 제공하므로 업로드하지 않는다. |
| 로컬 도구 | `aws` CLI, `gh` CLI(두 저장소 관리 권한으로 로그인), Terraform `1.9.5`, Python 3.12 | |

## 2. 자격 증명과 전달 방식

GitHub에는 장기 AWS access key를 두지 않는다. 모든 GitHub Actions job은 짧은 GitHub OIDC token을 임시 Role 자격 증명으로 바꾼다. 계정 ID·ARN·버킷·테이블 이름 같은 식별 값은 GitHub Environment 변수와 보호된 Secret에만 둔다.

| 자격 증명 | 보관 | 수명 | 용도 | 전달 방식 |
| --- | --- | --- | --- | --- |
| 관리자 AWS 자격 증명 | 관리자 PC | 장기 | bootstrap, External ID·App Secret 생성, onboarding 스택 | PC를 떠나지 않는다. |
| 관리자 GitHub 로그인(`gh`) | 관리자 PC | 장기 | OIDC subject 조회, Environment·변수·Secret 설정 | 저장소에 저장하지 않는다. |
| GitHub OIDC token | job마다 GitHub가 발급 | 수 분 | AWS STS에 "이 저장소, 이 Environment"를 증명 | `aud`는 `sts.amazonaws.com`, `sub`는 Role trust의 `<subject prefix>:environment:<Environment>`와 같아야 한다. |
| 플랫폼 deploy Role 자격 | 실행 중인 job | 1시간(STS) | bootstrap이 허용한 foundation 스택과 Lambda 코드 업로드 | Environment 승인 뒤 workflow 입력의 Role ARN으로 assume. |
| Plan / Apply Role 자격 | 실행 중인 job | 1시간(STS) | `terraform plan`(읽기 + state lock) / 승인된 `terraform apply` | `configure-aws-credentials`가 Environment 변수의 Role ARN으로 얻는다. |
| External ID | 플랫폼 계정 Secrets Manager(workload 저장소마다 하나) | 교체 전까지 | read Role trust 조건. 호출자가 이 workload의 플랫폼 Worker임을 증명 | 플랫폼 관리자가 보호된 경로로 workload 계정 관리자에게 값을 주고, onboarding 스택이 NoEcho 파라미터 `ReadRoleExternalId`로 받는다. 저장소·PR·티켓·채팅에 복사하지 않는다. |
| GitHub App 자격(`app_id`, `installation_id`, `private_key`) | 플랫폼 계정 Secrets Manager | key 교체 전까지 | Worker가 필요할 때 저장소 하나·용도 하나로 좁힌 1시간 installation token을 직접 발급 | 플랫폼 관리자가 JSON으로 한 번 저장하고 플랫폼은 Secret ARN으로 읽는다. 사람이 token을 갱신하지 않는다. PAT는 지원하지 않는다. |
| 플랫폼 Worker Role 자격 | 플랫폼 Lambda | 1시간(STS) | External ID와 함께 customer-read Role로 `AssumeRole` | 플랫폼 관리자가 설정한 read Role ARN에만 허용된다. |

### GitHub OIDC subject

Role trust는 GitHub가 실제로 발급하는 `sub`와 같아야 한다. immutable OIDC subject를 쓰는 저장소는 `repo:<owner>@<owner-id>/<repository>@<repository-id>:environment:<Environment>`를 발급하므로, 이름으로 조립한 `repo:<owner>/<repository>`는 모든 `AssumeRoleWithWebIdentity`에서 `Not authorized`로 실패한다. 조립하지 말고 읽는다.

```bash
gh api repos/<owner>/<repository>/actions/oidc/customization/sub --jq .sub_claim_prefix
```

`use_default`가 `false`(커스텀 claim 템플릿)이면 멈춘다. 이 trust들은 기본 subject만 지원한다. 플랫폼 저장소(§3)와 workload 저장소(§6) 각각에 대해 읽는다.

## 3. bootstrap

bootstrap은 첫 신뢰 경계를 만드는 단계라서 GitHub Actions가 아니라 플랫폼 관리자가 콘솔이나 CLI로 플랫폼 계정에서 한 번 실행한다(`infrastructure/cloudformation/platform-bootstrap.yaml`). 먼저 계정을 확인한다(`aws sts get-caller-identity`).

| 파라미터 | 값 |
| --- | --- |
| `ProjectName` | 소문자 프로젝트 이름. foundation과 같다. 리소스 이름은 `<project>-<environment>-*` |
| `PlatformEnvironment` | 짧은 환경 이름, 보통 `sandbox` |
| `FoundationStackName` | deploy Role이 관리할 수 있는 정확한 foundation 스택 이름 |
| `GitHubOidcSubjectPrefix` | 플랫폼 저장소에 대해 [§2](#github-oidc-subject)로 읽은 prefix |
| `ArtifactPreparationEnvironment` | `platform-artifact`(다른 보호 Environment를 골랐으면 그 이름) |
| `DeploymentApprovalEnvironment` | `platform-deploy`(다른 보호 Environment를 골랐으면 그 이름) |
| `ExistingGitHubOidcProviderArn` | 계정에 GitHub OIDC provider가 이미 있으면 그 ARN. 없을 때만 비운다 |

스택 태그 `Owner=<owner>`, `Project=<ProjectName>`, `Layer=bootstrap`을 붙인다(콘솔 Tags 단계, CLI `--tags`). CloudFormation이 하위 리소스로 전파한다([DEC-0030](DECISIONS.md#dec-0030)).

출력 `GitHubActionsDeploymentRoleArn`, `FoundationExecutionRoleArn`, `LambdaCodeBucketName`을 배포 기록에 남긴다. 이 값들이 foundation workflow에 필요한 AWS 식별자의 전부다. bootstrap은 workload 저장소, GitHub App, read Role, 애플리케이션 Secret을 만들지 않는다.

- deploy Role은 두 Environment subject만 믿고, `lambda/foundation/*` 업로드, 선언된 foundation 스택 관리, 실행 Role 전달만 할 수 있다. workload·Secrets Manager·Bedrock·`sts:AssumeRole` 권한은 없다.
- 실행 Role의 권한은 고정된 서비스 목록이고 foundation 템플릿은 따로 자란다. **foundation에 실행 Role이 만들 수 없는 서비스의 리소스가 생기면 그 리소스에서 `AccessDenied`가 나고 change set 전체가 롤백된다.** `tests/security/test_bootstrap_execution_role_covers_foundation.py`가 CI에서 둘을 대조하며, 그 테스트 때문에 bootstrap이 바뀌면 foundation을 dispatch하기 **전에** bootstrap을 다시 적용한다(콘솔: 스택 → Update → Replace current template, 또는 같은 파라미터·`--capabilities CAPABILITY_NAMED_IAM`·`--tags`로 `aws cloudformation deploy`).
- Lambda 코드 버킷과 OIDC provider가 이미 있는 계정은 `platform-bootstrap-roles.yaml` 변형을 쓴다.
- OIDC provider는 계정에 하나다. 다른 프로젝트의 IaC가 관리하는 provider를 재사용한다면, 그 프로젝트를 destroy할 때 provider가 지워진다는 점을 기억한다. 개인 sandbox에서는 실제로 다른 개인 프로젝트의 Terraform이 관리하므로, 그 프로젝트를 destroy하기 전에 provider를 그쪽 state에서 뺀다([2026-11-27 worklog](worklogs/2026-11-27.md)).

## 4. foundation 첫 배포 (`fixture`)

### 4.1 플랫폼 저장소 Environment

플랫폼 저장소에 Environment 두 개를 만든다. 둘 다 required reviewers를 걸고, bootstrap trust는 이 두 Environment subject만 deploy Role을 assume하게 한다. 첫 Environment(`platform-artifact`)는 변경 불가능한 Lambda 패키지를 만들거나 검증하는 승인, 두 번째(`platform-deploy`)는 그 패키지(commit·key·SHA-256·S3 Version ID)를 사람이 확인하고 배포하는 승인이다.

| 변수 | Environment | 값 |
| --- | --- | --- |
| `EXPECTED_AWS_ACCOUNT_ID` | 둘 다 | 같은 12자리 플랫폼 계정 ID. 두 job 모두 STS caller 계정을 이 값과 대조한다 |
| `OWNER_TAG` | `platform-deploy` | `Owner` 태그 값. 비어 있으면 거부된다 |
| `OIDC_SUBJECT_PREFIX` | `platform-deploy` | bootstrap의 `GitHubOidcSubjectPrefix`와 같은 값. 다르면 job이 AWS 자격 증명 전에 멈춘다 |
| `ASSESSMENT_MODE` | `platform-deploy` | 첫 배포는 `fixture`. 없거나 모르는 값이면 거부된다 |
| `POLICY_AUTHORING_MODEL_PROFILE_JSON` | `platform-deploy` | 승인된 `POLICY_AUTHORING` Model Profile JSON. 없으면 정책 후보 추출이 설정 단계에서 멈춘다 |
| `FRONTEND_CALLBACK_URL`, `FRONTEND_LOGOUT_URL` | `platform-deploy` | 배포한 SPA의 정확한 HTTPS URL. 없으면 Cognito가 `http://localhost:5173`을 쓴다([§8.3](#83-콘솔-호스팅)) |
| `FRONTEND_SPA_BUCKET_NAME`, `FRONTEND_DISTRIBUTION_ID` | `platform-deploy` | 콘솔을 호스팅할 때만, 둘 다 함께([§8.3](#83-콘솔-호스팅)) |

`fixture` 모드에서는 §7의 Secret 다섯 개가 모두 비어 있어야 한다. 이 모드의 Worker는 패키지에 든 합성 fixture만 처리한다.

### 4.2 dispatch

**Deploy Platform Foundation**(`.github/workflows/deploy-platform-foundation.yml`)을 기본 브랜치의 검토된 commit으로 dispatch한다. 입력 열 개:

| 입력 | 값 |
| --- | --- |
| `stack_name` | bootstrap `FoundationStackName` |
| `project_name` | bootstrap `ProjectName` |
| `environment` | `platform-artifact`(첫 보호 Environment) |
| `stack_environment` | bootstrap `PlatformEnvironment`, 보통 `sandbox` |
| `artifact_approval_environment` | `platform-deploy`(두 번째 보호 Environment) |
| `aws_region` | `fixtures/m1/assessment_model_profile.json`의 리전, 현재 `us-east-1` |
| `role_to_assume` | bootstrap `GitHubActionsDeploymentRoleArn` |
| `cloudformation_execution_role_arn` | bootstrap `FoundationExecutionRoleArn` |
| `lambda_code_s3_bucket` | bootstrap `LambdaCodeBucketName` |
| `assessment_scope_json` | 고객별 selector map. 첫 배포는 `{}` |

`platform-artifact` 승인 → 패키지 증거 검토 → `platform-deploy` 승인 순서로 진행한다. 성공하면 foundation 출력에서 `UserPoolId`, `UserPoolClientId`, `CognitoHostedUiDomain`, `HttpApiEndpoint`, `MetadataTableName`을 기록하고, Worker Role `<project>-<environment>-workflow-runtime`이 생겼는지 확인한다.

## 5. GitHub App과 External ID

플랫폼 관리자가 플랫폼 계정에서 한다. workload 저장소가 늘 때마다 External ID를 하나씩 더 만든다.

### 5.1 GitHub App

고객 조직에 GitHub App 하나를 등록한다([ADR-0028](adr/ADR-0028-github-app-scope-and-external-id-ownership.md)). workload 소유자가 이 App을 workload 저장소 **하나에만** 설치한다([§6.6](#66-github-app-설치)).

| App 권한 | 이유 |
| --- | --- |
| Contents: write | IaC 읽기, 조치 브랜치와 commit 생성 |
| Pull requests: write | 조치 PR 열기 |
| Actions: write | `terraform-plan`/`terraform-apply` dispatch, run과 artifact 조회 |
| Workflows | **주지 않는다.** workflow 파일을 고칠 수 있는 App은 승인 경계를 우회할 수 있다 |

Worker는 App 권한 전체를 쓰지 않는다. 발급하는 token마다 대상 저장소 하나와 용도 하나로 좁힌다. App에 없는 권한을 요청하면 GitHub가 거절하므로 fail-closed다.

| 용도 | token 권한 |
| --- | --- |
| 평가, IaC 읽기, commit 확인 | `contents: read` |
| 조치 PR | `contents: write`, `pull_requests: write` |
| plan/apply 실행과 결과 조회 | `contents: read`, `actions: write` |

설치 후 App 자격을 JSON으로 플랫폼 계정 Secrets Manager에 저장한다. Worker가 이 값으로 1시간 token을 직접 발급한다(`agent/runtime/github_app_token.py`). 평문 token 문자열도 받기는 하지만 1시간 뒤 만료되고 아무도 갱신하지 않는다.

```json
{"app_id": "<App ID>", "installation_id": "<installation ID>", "private_key": "-----BEGIN RSA PRIVATE KEY-----\n…"}
```

### 5.2 External ID

workload 저장소마다 무작위 External ID를 만들어 플랫폼 계정 Secrets Manager에 둔다. Secret에는 External ID 값만 넣는다. sandbox 스크립트는 `<project>-<environment>/external-id/<repository>` 이름에 영문·숫자 48자를 쓴다. 값은 보호된 경로로 workload 계정 관리자에게 주고, onboarding 스택이 파라미터로 받는다. AWS 권장 형태대로 External ID는 제3자(플랫폼)가 정해 상대에게 준다.

App 자격 Secret과 External ID Secret은 서로 다른 Secret이어야 한다. 전체 대상 목록에서 GitHub Secret ARN 집합과 External ID Secret ARN 집합은 겹치지 않아야 하며, 하나의 Secret이 두 역할을 겸할 수 없다(대상이 달라도 마찬가지).

## 6. workload onboarding

workload 소유자가 workload 계정의 관리자 자격 증명으로 한다. onboarding은 Terraform이 돌고 플랫폼이 결과를 읽기 위한 준비이며, 끝나도 workload 계정에는 workload 리소스가 아직 없다.

### 6.1 입력

| 입력 | 출처 | 예 |
| --- | --- | --- |
| `ProjectName`, `PlatformEnvironment` | 플랫폼 관리자 | `govlens`, `sandbox` |
| `PlatformWorkerRoleArn` | 플랫폼 관리자(foundation) | `arn:aws:iam::<platform account>:role/<project>-<environment>-workflow-runtime` |
| `GitHubOidcProviderArn` | workload 계정([§6.2](#62-github-oidc-provider)) | `arn:aws:iam::<account>:oidc-provider/token.actions.githubusercontent.com` |
| `WorkloadRepositorySubjectPrefix` | workload 저장소에 대해 [§2](#github-oidc-subject) | `repo:<owner>@<id>/<repository>@<id>` |
| `ReadRoleExternalId` | 플랫폼 관리자(§5.2 값, 보호된 경로) | 영문·숫자 48자 |
| `PlanEnvironment`, `ApplyEnvironment` | 기본값 | `workload-plan`, `workload-apply` |
| workload 정책 ARN | [§6.3](#63-workload-권한-정책) 출력 | Plan: 읽기 정책 / Apply: 읽기 + 쓰기 정책 |
| sandbox 버킷 이름 | workload 소유자 | 전역에서 고유하고 의미 없는 이름. 고객명·정책 문구·운영 식별자를 넣지 않는다 |
| Owner 태그 | workload 소유자 | 공통 `Owner` 태그 값 |

### 6.2 GitHub OIDC provider

계정마다 GitHub OIDC provider가 하나 필요하다. 있으면 재사용하고 없을 때만 만든다. 플랫폼과 같은 계정이면 bootstrap이 이미 만들었거나 재사용 중이다.

```bash
aws iam list-open-id-connect-providers
aws iam create-open-id-connect-provider \
  --url https://token.actions.githubusercontent.com --client-id-list sts.amazonaws.com
```

### 6.3 workload 권한 정책

Plan·Apply Role에 붙일 관리형 정책은 workload 소유자의 몫이다. 범용 템플릿은 workload가 어떤 서비스를 관리할지 모르므로, 첫 실행을 쉽게 하려고 `AdministratorAccess`나 와일드카드 쓰기를 주면 안 된다. [`customer-demo/onboarding/workload-policy.yaml`](https://github.com/a4527/GOVLENS-CUSTOMER/blob/main/onboarding/workload-policy.yaml)은 데모 workload용 참고본이다.

```bash
aws cloudformation deploy --stack-name <project>-<environment>-workload-policy \
  --template-file onboarding/workload-policy.yaml --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides ProjectName=<project> PlatformEnvironment=<environment> \
    SandboxBucketName=<sandbox bucket> ApprovedRegion=us-east-1 \
  --tags Owner=<owner> Project=<project> Layer=workload-onboarding
```

출력: `PlanPolicyArn`, `ApplyPolicyArn`.

### 6.4 onboarding 스택

[`workload-onboarding.yaml`](../infrastructure/cloudformation/workload-onboarding.yaml)은 state backend, Plan·Apply OIDC Role, read Role을 만든다. read Role trust는 플랫폼이 만든 External ID를 쓰며 스택이 Secret을 따로 만들지 않는다.

```bash
aws cloudformation deploy --stack-name <project>-<environment>-workload-onboarding \
  --template-file infrastructure/cloudformation/workload-onboarding.yaml \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides ProjectName=<project> PlatformEnvironment=<environment> \
    GitHubOidcProviderArn=<provider ARN> \
    WorkloadRepositorySubjectPrefix=<subject prefix> \
    PlatformWorkerRoleArn=<Worker role ARN> \
    ReadRoleExternalId=<External ID from the platform> \
    PlanWorkloadPolicyArns=<PlanPolicyArn> \
    ApplyWorkloadPolicyArns=<PlanPolicyArn>,<ApplyPolicyArn> \
  --tags Owner=<owner> Project=<project> Layer=workload-onboarding
```

실행 전에 change set을 검토한다(`--no-execute-changeset` 후 `aws cloudformation describe-change-set`). 기대값: 새 리소스 여섯 개(state 버킷과 버킷 정책, lock 테이블, Plan Role, Apply Role, read Role), `WorkloadRepositorySubjectPrefix`가 `gh api` 값과 같음. Worker Role이 없으면 trust 생성이 실패하므로 foundation 뒤에 실행한다.

| 출력 | 쓰는 곳 |
| --- | --- |
| `TerraformStateBucketName` | `TF_STATE_BUCKET` |
| `TerraformLockTableName` | `TF_LOCK_TABLE` |
| `TerraformPlanRoleArn` | `TF_PLAN_ROLE_ARN` |
| `TerraformApplyRoleArn` | `TF_APPLY_ROLE_ARN` |
| `CustomerReadRoleArn` | 플랫폼 대상 설정([§7](#7-foundation-재배포-live)) |

배포 후 read Role을 확인한다. trust는 `PlatformWorkerRoleArn`과 `sts:ExternalId` 조건만 허용하고, 권한은 읽기 전용이며 와일드카드 action이 없어야 한다. 필요한 읽기는 평가할 리소스 유형의 것뿐이다.

| 유형 | read Role에 필요한 action |
| --- | --- |
| S3 | `s3:ListAllMyBuckets`, `GetBucketPublicAccessBlock`, `GetEncryptionConfiguration`, `GetBucketPolicyStatus`, `GetBucketPolicy`, `GetBucketOwnershipControls`, `GetBucketLogging` |
| EC2 | `ec2:DescribeInstances`, `DescribeVolumes`, `DescribeSecurityGroups`, `DescribeSubnets` |
| RDS | `rds:DescribeDBInstances`, 연결된 VPC 보안 그룹 ingress용 `ec2:DescribeSecurityGroups` |
| ALB | `elasticloadbalancing:DescribeLoadBalancers`, `DescribeListeners`, `DescribeLoadBalancerAttributes` |

하나라도 빠지면 해당 좌표가 `INSUFFICIENT_EVIDENCE`가 된다. 거부된 읽기는 "설정 없음"이 아니라 읽기 실패다([ADR-0024](adr/ADR-0024-scoring-boundary-by-meaning.md)).

### 6.5 workload 저장소 Environment와 초기화

| Environment | 보호 | 변수 |
| --- | --- | --- |
| `workload-plan` | required reviewers, 배포 브랜치는 기본 브랜치만 | `AWS_REGION`, `TF_PLAN_ROLE_ARN`, `TF_STATE_BUCKET`, `TF_STATE_KEY`, `TF_LOCK_TABLE`, `SANDBOX_BUCKET_NAME`, `OWNER_TAG` |
| `workload-apply` | required reviewers, 배포 브랜치는 기본 브랜치만 | 같음, 단 `TF_PLAN_ROLE_ARN` 대신 `TF_APPLY_ROLE_ARN` |

- `TF_STATE_KEY`는 고객·저장소별로 state를 나눈다. 예: `state/<customer_id>/<repository_id>/sandbox.tfstate`.
- state 값, 버킷 이름, Owner 태그는 두 Environment에서 같아야 한다.
- Secret은 필요 없다. Role은 OIDC로 assume한다.

```bash
gh api -X PUT repos/<owner>/<repository>/environments/workload-apply --input - <<'EOF'
{"reviewers":[{"type":"User","id":<reviewer user id>}],
 "deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}}
EOF
gh api -X POST repos/<owner>/<repository>/environments/workload-apply/deployment-branch-policies \
  -f name=main -f type=branch
gh variable set TF_APPLY_ROLE_ARN --repo <owner>/<repository> --env workload-apply --body <ARN>
```

[`templates/workload-terraform-repository`](../templates/workload-terraform-repository/)를 workload 저장소 루트로 복사한다. 그대로 배포할 IaC가 아니라 시작용 템플릿이다. 첫 PR 전에:

1. 로컬 `backend.hcl`에 state 버킷, lock 테이블, 리전, `TF_STATE_KEY`를 채운다. 커밋하지 않는다.
2. `terraform init -backend-config=backend.hcl`과 `terraform providers lock`을 실행하고 `.terraform.lock.hcl`을 커밋한다. plan 재현에 필수다.
3. 아래 플랫폼 파일을 보안 의미를 바꾸지 않고 복사한다. App에는 Workflows 권한이 없으므로 workflow는 사람이 설치한다([ci/terraform/README](../ci/terraform/README.md)).

   | 플랫폼 저장소 | workload 저장소 |
   | --- | --- |
   | `ci/terraform/terraform-plan.yml` | `.github/workflows/terraform-plan.yml` |
   | `ci/terraform/terraform-apply.yml` | `.github/workflows/terraform-apply.yml` |
   | `ci/terraform/canonical_plan_hash.py` | `ci/terraform/canonical_plan_hash.py` |

4. Terraform `1.9.5`, saved plan만 apply, plan hash 검증, state `lineage`/`serial` 검증을 그대로 둔다.

이 state backend는 workload용이다. 플랫폼 foundation의 state가 아니다.

### 6.6 GitHub App 설치

§5.1의 App을 workload 저장소 하나에만 설치하고, 설치 ID를 플랫폼 관리자에게 알려 App 자격 Secret을 완성하게 한다.

### 6.7 플랫폼에 넘길 값

보호된 경로로 넘긴다. 두 Secret은 이미 플랫폼 계정에 있으므로 대상 설정에는 ARN만 들어간다.

| 값 | 출처 | 대상 필드 |
| --- | --- | --- |
| 저장소 `<owner>/<repository>`와 기본 브랜치 | workload 소유자 | `github_repository`, `branch` |
| workload AWS 계정 ID | workload 소유자 | `aws_account_id` |
| `CustomerReadRoleArn` | workload 소유자(§6.4 출력) | `aws_read_role_arn` |
| 평가할 리소스 | workload 소유자 | `s3_bucket_id` 또는 `resources` |
| External ID Secret ARN | 플랫폼 관리자 | `aws_external_id_secret_id` |
| GitHub App 자격 Secret ARN | 플랫폼 관리자 | `github_token_secret_id` |

## 7. foundation 재배포 (`live`)

> **주의:** 실제 고객 대상으로 `live`를 배포하기 전에 Golden release gate 승인이 필요하다([GOLDEN-RELEASE-GATE](evaluations/GOLDEN-RELEASE-GATE.md)). 승인된 dataset·prompt·rubric 버전과 정리된 gate 결과를 남긴 뒤 진행한다. 일반 벤치마크 dry-run은 모델 선택 근거일 뿐 이 승인이 아니다.

`platform-deploy` Environment에 Secret 다섯 개를 넣고 `ASSESSMENT_MODE`를 `live`로 바꾼다. Secret은 workflow 입력이 아니며 이슈·PR·로그·파일에 복사하지 않는다. `live`에서는 앞의 세 개가 모두 필수다.

| Secret | 값 |
| --- | --- |
| `ASSESSMENT_RUNTIME_JSON` | 아래 형식의 승인된 대상 JSON 배열 |
| `ASSESSMENT_SECRET_ARNS` | 대상들의 자격 Secret ARN(App 자격·External ID) 합집합, 쉼표 구분 |
| `ASSESSMENT_READ_ROLE_ARNS` | 정확한 customer-read Role ARN, 쉼표 구분 |
| `DEPLOYMENT_RUNTIME_JSON` | 승인된 배포 대상 정확히 하나의 JSON 배열(고객·저장소·전체 이름, App 자격 Secret ARN, AWS 계정, read Role ARN, External ID Secret ARN, 리소스 유형) |
| `DEPLOYMENT_GITHUB_SECRET_ARNS` | 그 저장소의 App 자격 Secret ARN, 쉼표 구분 |

뒤의 두 개는 함께 있거나 함께 없어야 한다(workflow와 템플릿 Rule `DeploymentCommitResolutionAllOrNone`이 모두 검사). 둘 다 비우면 조치 PR 쓰기와 apply 대상 commit 해석이 fail-closed로 남고, `ACTUAL_SYNC`만 동작한다.

S3 대상 하나의 형식:

```json
[
  {
    "customer_id": "<Cognito customer claim>",
    "repository_id": "<product repository ID>",
    "branch": "main",
    "github_repository": "<owner>/<repository>",
    "github_token_secret_id": "<GitHub App credential Secret ARN>",
    "aws_account_id": "<12-digit workload AWS account ID>",
    "aws_read_role_arn": "<exact customer-read Role ARN>",
    "aws_external_id_secret_id": "<External ID Secret ARN>",
    "s3_bucket_id": "<approved sandbox bucket name>"
  }
]
```

리소스가 여럿이거나 S3가 아니면 `s3_bucket_id` 대신 `resources`를 쓴다. 둘 중 하나만 쓴다.

```json
"resources": [
  {"resource_type": "AWS::S3::Bucket", "resource_id": "<approved bucket name>"},
  {"resource_type": "AWS::EC2::Instance", "resource_id": "<i-…>"},
  {"resource_type": "AWS::RDS::DBInstance", "resource_id": "<DB instance identifier>"},
  {"resource_type": "AWS::ElasticLoadBalancingV2::LoadBalancer", "resource_id": "<load balancer ARN>"}
]
```

- `resource_type`은 이 네 가지뿐이다. Actual 읽기 adapter가 없는 유형은 배포 전에 거부된다. Assessment API는 Repository와 Policy Profile만 받고, Worker가 이 목록 전체로 평가 계획을 펼친다. 목록 밖 리소스는 읽을 때 거부된다.
- 평가 대상 revision은 둘 중 하나로 정한다([ADR-0027](adr/ADR-0027-assessment-revision-follows-branch-head.md)). `branch`는 평가를 시작할 때 그 브랜치 HEAD를 읽어 평가 전체를 그 commit에 고정한다. 바뀌는 저장소에 쓴다. `commit_sha`는 검토된 40자 SHA 하나로, 다음 배포까지 고정된다.
- `github_repository`는 URL이 아니라 `<owner>/<repository>` 경로다. owner는 영숫자 1–39자(중간 하이픈 하나씩 허용), repository는 영문·숫자·`.`·`_`·`-` 1–100자이고 영숫자를 하나 이상 포함하며 `.`·`..`가 아니다. 공백·제어 문자·쿼리·escape·백슬래시·추가 경로는 자격 증명 설정 전과 Worker에서 다시 거부된다.

foundation을 §4.2와 같은 입력으로 다시 dispatch하되, `assessment_scope_json`에 대상과 정확히 같은 고객·저장소를 넣는다.

```json
{"<customer-id>":[{"repository_id":"<product-repository-id>"}]}
```

selector는 Repository 경계만 정한다. Policy Profile은 평가마다 고객 partition의 Catalog에서 고른다([ADR-0023](adr/ADR-0023-policy-to-rule-authoring.md)). `policy_profile_id` 키를 넣으면 검증에서 실패한다. workflow는 모드, selector와 대상의 일치, 저장소 식별자, ARN 집합과 자격 역할 분리, 계정, Model Profile 리전을 자격 증명 설정 전에 검사한다.

배포 후 지켜져야 할 것:

- App은 `github_repository` 하나에만 설치돼 있고 권한은 §5.1과 같다.
- customer-read Role은 플랫폼 Worker Role만 믿고, External ID를 요구하며, 쓰기 권한이 없다.
- deploy Role은 세 값을 스택에 넘기기만 하고, Worker Role은 나열된 Secret만 읽고 나열된 read Role만 assume하며 승인된 모델만 호출한다.
- `AssessmentScopeJson`이 API 경계에서 같은 고객·저장소를 따로 허용한다.

설정한 commit, 저장소 식별자, 고객, 계정, Role, Secret 중 하나라도 맞지 않으면 Worker는 fail-closed로 멈추고, 설정되지 않은 저장소나 계정으로 넘어가지 않는다.

## 8. 정책 카탈로그와 사용자

### 8.1 정책 카탈로그 게시

foundation과 같은 revision에서 카탈로그 계획을 먼저 dry-run으로 검증한다.

```bash
.venv/bin/python scripts/publish_policy_catalog.py \
  --customer-id "<approved-customer-id>" \
  --table-name "<MetadataTableName>" \
  --region us-east-1 \
  --dry-run
```

`--dry-run` 없이 게시하는 것은 DynamoDB 쓰기다. 대상 테이블 하나에 `GetItem`/`PutItem`만 가진 별도 승인 신원(운영자 또는 CI)으로 실행하고, deploy Role이나 실행 Role을 넓히거나 재사용하지 않는다. 변경 불가능한 key가 다르면 멈춘다.

이어서 같은 방식으로 `--registry isms-p-2023`을 붙여 ISMS-P 인증 기준선을 게시한다([ADR-0026](adr/ADR-0026-isms-p-as-operator-baseline.md)). MANUAL Rule 101개, 기술 항목 11개의 근거가 되는 자동 평가 Rule 15개, `profile-isms-p-baseline@v2`(120항목, 그중 `isms-p-2023` source 하나는 이미 있으므로 바이트 단위로 같아야 함)를 쓴다. 고객은 표준 원문을 올리지 않고, 리뷰어가 자기 Profile을 게시할 때 이 Profile을 `baseline`으로 고른다. 다시 실행하면 모든 항목이 이미 같다고 보고한다. registry가 새 Profile 버전을 선언하면 이전 버전은 남고 current pointer만 옮겨진다. 동시에 pointer가 바뀐 partition이 있으면 멈추므로 다시 실행한다.

사내 정책은 콘솔에서 업로드 → 검증 → 파싱 → 정규화 → 사람 승인을 거쳐 Rule이 된다([POLICY_INGESTION](design/POLICY_INGESTION.md)).

### 8.2 Cognito 사용자

스택은 `Admin`·`User` 그룹만 만들고 초기 비밀번호를 만들거나 저장하지 않는다. 자가 가입은 꺼져 있다. 플랫폼 관리자가 승인된 자격 증명으로 **첫 Admin 한 명만** CLI로 만들고, 나머지 사용자는 그 Admin이 콘솔 사용자 관리에서 만든다(콘솔이 만든 사용자는 Admin과 같은 고객 값을 받는다). 비밀번호나 access token을 저장소·셸 기록·PR에 남기지 않는다.

```bash
aws cognito-idp admin-create-user --user-pool-id '<UserPoolId>' \
  --username '<controlled-email>' \
  --user-attributes Name=email,Value='<controlled-email>' Name=email_verified,Value=true \
    Name=custom:customer_id,Value='<approved-customer-id>'
aws cognito-idp admin-add-user-to-group --user-pool-id '<UserPoolId>' \
  --username '<controlled-email>' --group-name Admin
```

`custom:customer_id`가 없으면 로그인은 되지만 Backend가 모든 요청을 거부한다. 값은 `AssessmentScopeJson`의 고객과 같아야 평가를 요청할 수 있다. Cognito가 임시 비밀번호를 메일로 보내고 Hosted UI가 첫 로그인 때 새 비밀번호를 받는다. 사용자가 자기 속성 중 고칠 수 있는 것은 `email`뿐이다(앱 클라이언트 `WriteAttributes`). Policy Profile은 사용자에게 지정하지 않고 평가할 때 게시된 것 중에서 고른다([DEC-0033](DECISIONS.md#dec-0033)).

### 8.3 콘솔 호스팅

콘솔(SPA)은 foundation과 별도인 [`frontend-spa.yaml`](../infrastructure/cloudformation/frontend-spa.yaml)(비공개 S3 + CloudFront OAC) 스택에 둔다. 콘솔을 다시 배포해도 API·인증·데이터 스택이 위험해지지 않게 하려는 분리다.

1. 플랫폼 관리자가 `ProjectName`·`Environment`를 foundation과 같게 해서 스택을 배포한다(템플릿 기본 `ProjectName`은 옛 이름이라 반드시 지정). 출력 `SpaBucketName`, `DistributionId`, `ConsoleUrl`을 기록한다.
2. `platform-deploy`에 `FRONTEND_SPA_BUCKET_NAME`(`<project>-<environment>-frontend-<account>`와 같아야 함)·`FRONTEND_DISTRIBUTION_ID`와 `FRONTEND_CALLBACK_URL`·`FRONTEND_LOGOUT_URL`(`ConsoleUrl`)을 넣고 foundation을 다시 배포한다. 이때 콘솔 전용 배포 Role(`FrontendDeploymentRoleArn`)이 생긴다. 이 Role은 그 버킷 쓰기와 그 배포 무효화만 할 수 있다.
3. **Deploy Frontend**(`.github/workflows/deploy-frontend.yml`)를 dispatch한다. 고정된 commit에서 SPA를 빌드해 해시를 기록하고, 보호 Environment 승인 뒤 배포한다.

콘솔을 호스팅하기 전에는 로컬에서 확인할 수 있다. 이때만 Cognito 기본 callback `http://localhost:5173`을 쓴다. Secret은 넣지 않는다.

```bash
export VITE_API_BASE_URL='<HttpApiEndpoint>'
export VITE_COGNITO_DOMAIN='<CognitoHostedUiDomain>'
export VITE_COGNITO_CLIENT_ID='<UserPoolClientId>'
export VITE_COGNITO_REDIRECT_URI='http://localhost:5173'
npm --prefix apps/frontend run dev
```

`http://localhost:5173`에서 **Cognito로 로그인**을 눌러 Hosted UI로 로그인한다. SPA는 PKCE로 authorization code를 교환하고 access token을 session storage에만 둔다.

## 9. 첫 workload 배포와 E2E 확인

### 9.1 plan smoke

플랫폼 Deployment를 만들기 전에 Plan Role trust, state backend, 읽기 전용 정책이 동작하는지 확인한다.

```bash
gh workflow run terraform-plan.yml --repo <owner>/<repository> --ref main \
  -f deployment_id=smoke-<date> -f commit_sha=$(git rev-parse origin/main)
```

`workload-plan` 실행을 승인한다. 기대값: OIDC 단계의 `Authenticated as assumedRoleId …:GitHubActions`, 성공한 `terraform state pull`, `Plan:` 줄. AWS는 바뀌지 않는다. smoke 실행에는 플랫폼 Deployment가 없으므로 절대 apply를 승인하지 않는다.

### 9.2 안전한 첫 리소스

starter의 첫 리소스는 비공개 S3 버킷 하나다(public access block, bucket-owner-enforced, 기본 암호화, TLS 전용 버킷 정책, `force_destroy = false`).

1. 초기화한 lock 파일과 안전한 S3 기준선을 담은 PR을 연다.
2. 리뷰어가 기본 브랜치에 병합한다.
3. 그 merge commit으로 플랫폼 Deployment를 만든다. 플랫폼이 workload 저장소의 plan workflow를 dispatch한다.
4. plan과 매핑된 S3 버킷을 확인한다. 파괴적 변경이 있거나 state가 바뀌었으면 수동 검토로 멈춘다.
5. 플랫폼 승인과 `workload-apply` Environment 승인을 거친다. apply workflow는 저장된 plan만 쓰고 hash와 state를 다시 검사한다.
6. 플랫폼의 읽기 전용 경로로 버킷을 확인하고, 승인된 비민감 실행 증거만 고객 저장소에 남긴다.

이 기준선이 끝나기 전에 일부러 취약한 설정을 넣지 않는다. 조치 시연은 별도로 검토한 PR로, 같은 plan·승인·apply 경로를 거친다.

### 9.3 평가 E2E

콘솔에 로그인해 설정한 저장소와 Policy Profile로 평가를 요청한다. 보고서에 `AWS_ACTUAL` 결과, coverage 100%, 저장된 Finding·Readiness Score가 나오면 된다. 고객이 관리하는 증거 참조와 workflow run URL만 기록한다.

## 10. 단일 계정 sandbox 단축 경로

개인 sandbox는 플랫폼과 workload를 한 계정에 둔다([DEC-0030](DECISIONS.md#dec-0030)). [`scripts/sandbox-bootstrap.sh`](../scripts/sandbox-bootstrap.sh)가 위 경로를 순서대로 다시 실행하고, 이미 있는 것은 건너뛴다. 단계마다 change set을 미리 보여 주고 확인을 받는다(`--yes`로 생략). 모든 스택에 `Owner`·`Project`·`Layer` 태그를 붙이고 계정·Owner 값은 환경 변수에서만 받는다.

| 단계 | 하는 일 | 이 문서의 절 |
| --- | --- | --- |
| `platform` | bootstrap 스택(OIDC provider·deploy/실행 Role·코드 버킷), 플랫폼 저장소의 `OIDC_SUBJECT_PREFIX` 변수 | §3 |
| `foundation` | 보호된 foundation workflow dispatch(로컬 배포는 하지 않음) | §4, §7 |
| `customer` | workload subject 조회, External ID Secret 생성·재사용, workload-policy·onboarding 스택 | §5.2, §6 |
| `status` | GitHub Environment·Secret에 넣을 스택 출력 | |
| `recover-foundation` | sandbox 전용. 깨진 foundation 스택과 이름이 고정된 Retain 리소스(메타데이터 테이블, Artifact·감사 버킷, CloudTrail trail, Cognito user pool)를 지운다. 평가 기록·감사 로그·사용자가 **삭제된다** | |

`recover-foundation`은 `PLATFORM_ENVIRONMENT=sandbox`에서만 돌고, 정상 스택은 `FORCE_RECOVER=1` 없이는 거부하며, `--yes`여도 리소스 prefix를 직접 입력해야 한다. 고객 환경에서는 쓰지 않는다. 고객 환경은 감사 로그와 평가 기록을 살리도록 CloudFormation resource import로 복구한다.

| 환경 변수 | 의미 |
| --- | --- |
| `EXPECTED_AWS_ACCOUNT_ID` | 현재 자격 증명이 다른 계정이면 멈춘다 |
| `OWNER_TAG` | 공통 `Owner` 태그 |
| `SERVICE_REPOSITORY` | 플랫폼 저장소 `<owner>/<repository>` |
| `WORKLOAD_REPOSITORY` | workload 저장소 `<owner>/<repository>`(`customer` 단계) |
| `SANDBOX_BUCKET_NAME` | workload 정책의 sandbox 버킷 이름(`customer` 단계) |
| 선택 | `PROJECT_NAME`(`govlens`), `PLATFORM_ENVIRONMENT`(`sandbox`), `AWS_REGION`(`us-east-1`), `CUSTOMER_DEMO_DIR`(`../customer-demo`), `ARTIFACT_ENVIRONMENT`(`platform-artifact`), `DEPLOY_ENVIRONMENT`(`platform-deploy`), `ASSESSMENT_SCOPE_JSON` |

`gh`는 두 저장소를 읽을 수 있어야 하고, `platform` 단계는 플랫폼 저장소 관리자 권한이 필요하다. 한 계정이므로 `customer` 단계가 §5.2의 플랫폼 관리자 역할도 맡는다.

## 11. 체크리스트

**플랫폼**

- [ ] 플랫폼 계정·`us-east-1`·Bedrock 모델 사용 확인
- [ ] 플랫폼 저장소(private, 유료 플랜), `platform-artifact`·`platform-deploy` reviewers와 변수
- [ ] bootstrap 스택 배포, 출력 기록
- [ ] foundation `fixture` 배포, Worker Role 확인
- [ ] GitHub App 등록(Contents·Pull requests·Actions write, Workflows 없음), App 자격 Secret
- [ ] workload별 External ID Secret, 값은 보호된 경로로 전달

**workload**

- [ ] 운영과 분리된 sandbox 계정과 책임자 승인
- [ ] workload 저장소(private)와 기본 브랜치 보호
- [ ] GitHub OIDC provider 존재, workload 저장소 subject prefix를 `gh api`로 읽음
- [ ] Plan(읽기 전용)·Apply 정책 검토
- [ ] onboarding 스택 배포, change set과 read Role trust 검토
- [ ] `workload-plan`·`workload-apply` reviewers·기본 브랜치 제한·변수
- [ ] starter 복사, backend 설정, `.terraform.lock.hcl` 커밋, plan/apply workflow 수동 설치
- [ ] plan smoke 성공
- [ ] App을 이 저장소에만 설치
- [ ] §6.7 값을 보호된 경로로 전달

**연결**

- [ ] Golden release gate 승인
- [ ] `platform-deploy` Secret 다섯 개, `ASSESSMENT_MODE=live`, foundation 재배포
- [ ] 정책 카탈로그·ISMS-P 기준선 게시, Cognito 사용자
- [ ] 첫 안전한 S3 기준선 PR 병합과 승인된 apply
- [ ] 평가 E2E 확인

하나라도 빠졌으면 플랫폼 Deployment를 만들거나 권한을 더 주기 전에 멈춘다.
