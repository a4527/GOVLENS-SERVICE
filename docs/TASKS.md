# Govlens 작업 목록

상태 표기: `TODO`, `IN PROGRESS`, `DONE`, `BLOCKED`, `CANCELLED`. 요구사항은 [PRD](PRD.md)에 정의한다. 수용 기준은 확인할 동작·경계 중심으로 적고 요구사항·설계 상세는 복사하지 않는다.

2026-11-23 이전 팀 프로젝트 기간의 마일스톤(M0–M4)·역할별 진행 기록은 [archive/PROGRESS-team-2026.md](archive/PROGRESS-team-2026.md)에 원문으로 보존한다. 아래 항목은 그 문서의 Current "다음"·Next·Blocked 중 아직 열려 있는 것을 개인 프로젝트 기준으로 옮긴 것이다.

## 설계와 결정

| ID | 우선순위 | 상태 | 작업 / 완료 기준 |
| --- | --- | --- | --- |
| D-01 | P0 | DONE | 개인 프로젝트 전환 결정 기록. [DEC-0028](DECISIONS.md#dec-0028) Accepted, ADR-0001 대체 범위 표시 |
| D-02 | P2 | DONE | Worker LangGraph 미도입 결정 기록. [DEC-0029](DECISIONS.md#dec-0029) Accepted, ADR-0005 대체 범위 표시 |
| D-04 | P2 | IN PROGRESS | 아키텍처 그림 3종 정리([2026-11-29 worklog](worklogs/2026-11-29.md)). ① 구조: README SVG(`scripts/generate_architecture_diagram.py`)가 C4 Container 요약이고, 역할별 모델명을 승인된 Model Profile에서 읽어 `tests/unit/test_architecture_diagram.py`가 커밋본과의 차이를 잡는다. 구조 그림의 번호 배지 1~5가 흐름 단계와 같다. ② 흐름: [DESIGN Closed-loop flow](DESIGN.md#closed-loop-flow)의 단계별 시퀀스 다이어그램 5장이 단계별 DynamoDB·S3 읽기·쓰기와 Policy Context Tool을 보여 주고, GitHub 본문 폭(약 980px)에서 글자가 읽힌다. ③ 배포·보안: 두 장(배포 경로는 [RUNBOOK](RUNBOOK.md#0-전체-순서), 런타임 보안과 IAM Role 표는 [DESIGN Security](DESIGN.md#security). `scripts/generate_deployment_diagrams.py`로 생성한 아이콘·직선 SVG)이 스택·OIDC·Role 신뢰·Secret·CloudTrail·CloudWatch 연결을 보여 준다. 세 그림 모두 미배포 연결을 ◇ planned로 표시한다. 남은 것: GitHub에서 SVG 세 장의 글꼴과 DESIGN 흐름 Mermaid(한글 포함)가 렌더링되는지 PR 화면에서 확인 |
| D-05 | P3 | DONE | 모델 선택 문서 정리. [BEDROCK_MODEL_SELECTION](evaluations/BEDROCK_MODEL_SELECTION.md)의 Deployment 행이 "추천 후보, 승인 Profile 전환 대기"로 남아 있어 "Deployment는 모델을 호출하지 않는다"([ADR-0020](adr/ADR-0020-post-deploy-verification-and-comparison.md))와 다르게 읽힌다. 해당 행을 근거 기록으로만 표시하고 ADR-0020을 링크한다. 2026-12-02: 표·해석·재검증 절·진행표의 Deployment 언급 5곳을 근거 기록으로 바꾸고 ADR-0020 링크 |
| D-03 | P1 | DONE | 배포 이름 정리([DEC-0031](DECISIONS.md#dec-0031)). 1단계: 워크플로·CloudFormation 템플릿·배포 스크립트·Environment·배포 변수·Layer 태그·운영 문서 이름에 `platform`/`workload`를 쓰고 마일스톤 번호가 없다(두 저장소). 2단계: Python 클래스·함수·모듈, `fixtures/synthetic`·`m1`·`m4`, 테스트 파일·클래스 이름, 현행 문서·주석의 마일스톤 표기를 뺀다. 기록 문서 본문과 평가 버전 ID는 그대로이고, 옛 이름은 기록 문서에만 남는다. V-03 배포 전에 1단계 |
| D-06 | P0 | DONE | 안 쓰는 파일·정합성이 안 맞는 파일 정리(두 저장소, [2026-12-01 worklog](worklogs/2026-12-01.md)). LangGraph `StateGraph` 래퍼·Layer·빌드 스크립트·Foundation 파라미터 제거([DEC-0035](DECISIONS.md#dec-0035)), 배포 경로 없는 데모 VOD 스택·문서 삭제, 두 번째 런북 `infrastructure/parameters/platform-foundation-sandbox-deployment-runbook.md` 삭제(CloudTrail 감사 확인은 [RUNBOOK §4.3](RUNBOOK.md#43-artifact-감사-확인-선택), 보안 테스트가 RUNBOOK을 읽음), 빈 scaffold(`tools/`, `agent/{nodes,prompts,validators}`, `packages/governance`, `ci/scripts`) 삭제, `.env.example`·README·parameters README를 실제 사용 값에 맞춤, `.chip*` CSS 삭제, 깨진 `sandbox/PLATFORM_DEPLOYMENT.md` 링크 교체, 배포 경로·런타임 보안 그림에 플랫폼 DynamoDB 표시. 관측 route는 O-05를 위해 유지하고 DESIGN·API에 미연결(404)로 표시. GOVLENS-CUSTOMER의 빈 `multiresource.tf` 삭제. 2026-12-01 Foundation 재배포 후 Lambda Layer 제거 확인 |

## 기능 구현

| ID | 우선순위 | 상태 | 작업 / 완료 기준 |
| --- | --- | --- | --- |
| F-01 | P1 | DONE | EC2/RDS/ALB Golden Case 27개(EC2 3·RDS 4·ALB 2 Rule × IAC/AWS_ACTUAL/DRIFT)를 운영 평가 경로로 5회씩 실행해 모두 통과했다. [측정 결과](evaluations/data/resource-golden-20261201.json), [검증 조건](worklogs/2026-12-01.md#f-01-ec2rdsalb-golden-반복-평가). |
| F-02 | P2 | DONE | INITIAL의 고정 commit HCL에서 대상과 명시적 값이 확정되는 경우 Catalog 술어로 판정한다. `decided_by: CODE`와 Terraform 블록 근거를 반환한다. 동적 값과 모호한 연결은 기존 평가 경로로 보낸다. [ADR-0031](adr/ADR-0031-initial-assessment-static-terraform.md), [검증](worklogs/2026-12-01.md#f-02-initial-terraform-리터럴-판정). |
| F-03 | P2 | DONE | Admin 감사 이력 화면에서 `GET /audit-events`로 이벤트 상세·종류 필터·커서 페이지를 표시한다. [API](design/API.md#admin-감사-이력-조회-get-audit-events), [검증](worklogs/2026-12-01.md#f-03f-04f-11-감사실행-이력과-관측비용-화면). |
| F-04 | P2 | IN PROGRESS | 배포 상세의 Admin 화면에서 `GET /deployments/{id}/observability`의 일곱 항목과 미수집 상태를 표시한다. 브라우저에서 응답·404를 검증했다. O-05가 연결되면 실제 결과로 확인한다. [API](design/API.md), [검증](worklogs/2026-12-01.md#f-03f-04f-11-감사실행-이력과-관측비용-화면). |
| F-05 | P2 | TODO | IAM 리소스 평가 확장. 계정 단위 root MFA·root 액세스 키·비밀번호 정책은 F-09에서 자동 판정된다([ADR-0030](adr/ADR-0030-account-level-technical-controls.md)). 남은 ISMS-P 2.5.1(계정 수명주기·미사용 자격)·2.5.2(개인별 식별)·2.5.6(권한 검토, Access Analyzer)을 자격 증명 보고서·Access Analyzer 근거로 Rule로 만들고 read Role·Golden Case를 갖춘다. 선행 작업 F-01·V-05 완료 |
| F-06 | P3 | DONE | CloudTrail 리소스 평가 추가. 2026-12-01 F-09에서 계정 좌표의 `CLOUDTRAIL_ENABLED`(로깅 중인 다중 리전 trail, 로그 파일 검증)로 2.9.4·2.9.5·2.11.3에 답한다([ADR-0030](adr/ADR-0030-account-level-technical-controls.md)). 라이브 확인은 V-05 |
| F-07 | P2 | DONE | Remediation Worker의 LangGraph 전환 여부 결정. 채택하지 않음([DEC-0029](DECISIONS.md#dec-0029)). README·DESIGN·C4·ADR-0005의 "Worker = LangGraph subgraph" 설명을 구현에 맞췄다 |
| F-08 | P0 | DONE | 모델 재선정. 런타임 어댑터·현재 prompt로 네 역할을 F-09·F-10 반영 뒤 다시 재고 배정했다: Assessment·Parent·Policy Authoring = Claude Haiku 5.5, Remediation = Claude Sonnet 5.5([측정 기록 §7](evaluations/data/model-reselection-20261201.md#7-재측정과-배정-f-09f-10-반영-뒤-2026-12-01)). 같은 변경에서 어댑터의 reasoning 모델 대응(`packages/common/bedrock.py`), Model Profile JSON(Policy Authoring은 `fixtures/model-profiles/policy_authoring_model_profile.json`), IAM 모델 ARN을 바꿨다. 2026-12-01 Foundation 재배포와 `POLICY_AUTHORING_MODEL_PROFILE_JSON` 적용 확인. 남은 것: 새 Profile의 라이브 확인(V-05)과 Golden gate(V-07) |
| F-09 | P0 | DONE | 수동 검토(MANUAL) 항목을 검증할 방법. 2026-12-01 사용자가 "기술 통제 자동화"를 골랐다([ADR-0030](adr/ADR-0030-account-level-technical-controls.md), DEC-0036). Catalog에 RDS 다중 AZ·백업 보존(7일)과 계정 단위 통제 7개(root MFA·root 액세스 키·비밀번호 정책 8자+복잡도·CloudTrail·GuardDuty·Inspector·KMS 교체)를 넣고, 숫자 술어 `AT_LEAST`·`AT_MOST`를 추가했다. 계정 좌표 `AWS::Account::SecurityPosture`는 모든 대상이 자동으로 갖는다. 기준선 r3/v4에서 `NOT_YET_SUPPORTED`는 15개 → 5개, 자동 판정 항목은 11개 → 21개다. read Role에 읽기 action 10개를 추가했다. 단위·보안 테스트로 확인했다. 2026-12-01 onboarding 스택 갱신과 기준선 v4 게시를 확인했다. 새 기술 통제의 라이브 확인은 V-05 |
| F-10 | P1 | DONE | 평가 규칙·기준 점검. 2026-12-01에 고친 것은 다음과 같다. ① 버킷 정책 제한·TLS 전용을 코드 술어로 판정한다(`NO_BROAD_POLICY_ALLOW`·`DENIES_INSECURE_TRANSPORT`). 해석이 필요한 모양만 판정을 보류하고 모델에 넘긴다. Deny만 있는 정책은 PASS다(V-16). ② 모델이 근거로 Terraform 주소를 적으면 그 블록을 선언한 파일 locator로 바꾼다. ③ Policy Q&A 문맥을 "앞 40개"에서 글자 예산(48k)으로 바꿔 기준선 전체가 실린다. 예산을 넘으면 질문과 관련된 Rule을 먼저 싣고, 빠진 수를 문맥에 적는다. 조치 후 IaC 오판은 모델 교체(F-08)로 처리했다. 그 뒤 F-08 재측정·배정을 마쳤다 |
| F-11 | P1 | DONE | 고객 범위의 평가·조치·배포 목록과 콘솔 실행 이력을 연결했다. 재로그인 후 기존 상세와 배포 후 검증 비교를 열 수 있으며 기존 작업 소유권을 적용한다. [API](design/API.md#실행-이력-조회), [검증](worklogs/2026-12-01.md#f-03f-04f-11-감사실행-이력과-관측비용-화면). |

## 검증과 운영

| ID | 우선순위 | 상태 | 작업 / 완료 기준 |
| --- | --- | --- | --- |
| V-01 | P0 | DONE | 로컬 개발 환경과 기준선. `.venv`(uv) + CI 동일 명령으로 ruff·unittest 4종·frontend build·gitleaks 통과 ([worklog](worklogs/2026-11-23.md)) |
| V-02 | P0 | DONE | 잔존 AWS 리소스·비용 점검과 운영 계정 결정. 팀 sandbox 계정은 접근할 수 없어 점검 불가(팀 쪽 정리 대상), 개인 계정에는 Govlens 리소스가 없음을 17개 리전에서 확인했다. 단일 계정·Foundation 유지·workload 매일 삭제로 결정([DEC-0030](DECISIONS.md#dec-0030), [worklog](worklogs/2026-11-23.md)) |
| V-03 | P1 | DONE | 개인 계정 sandbox 구성. V-11 bootstrap으로 플랫폼 bootstrap·Foundation·고객 onboarding을 배포하고, 두 저장소에 보호 Environment·Secret·Variable과 GitHub App을 설정했다. 2026-11-30 Foundation live 배포와 고객 plan smoke를 확인했다([worklog](worklogs/2026-11-30.md)). 2026-12-01 onboarding의 F-09 읽기 권한 10개를 반영하고 최신 Foundation live를 배포했다. Cognito Admin의 고객 범위와 ISMS-P v4 게시·재실행을 확인했다([worklog](worklogs/2026-12-01.md#v-03-sandbox-갱신)). |
| V-04 | P1 | DONE | 고객 read Role 권한 반영(`workload-onboarding.yaml`의 read Role이 아래 권한을 포함하므로 V-11 배포로 충족 예정). S3 `GetBucketPolicy`/`GetBucketOwnershipControls`/`GetBucketLogging`, EC2 `DescribeSubnets`가 배포된 read Role에 있다 ([RUNBOOK §6.4](RUNBOOK.md#64-onboarding-스택)). V-03 이후. 2026-11-30 배포된 `*-customer-read` Role에서 네 권한 확인, 쓰기·와일드카드 없음, trust는 Worker Role + External ID만([worklog](worklogs/2026-11-30.md)) |
| V-05 | P1 | DONE | 폐루프 라이브 E2E. Sandbox에서 Assessment → Finding → Remediation PR → plan → 승인 → apply → 자동 재평가 126/126을 확인했다. 사용자가 E2E 완료를 확인했다. [검증 기록](worklogs/2026-12-01.md#v-05v-14-sandbox-e2e) |
| V-06 | P1 | TODO | 점수 경계 라이브 회귀 측정. `evaluations/data/score-boundary-20260905.md` §3 절차를 자격 증명 환경에서 실행하고 CODE/MODEL 판정별 정확도·일치율을 기록한다 |
| V-07 | P2 | TODO | Golden release gate 실측. Post-Deploy 18 Case × 5 run observation bundle로 `scripts/evaluate_golden_release_gate.py` sanitized report를 만든다 ([GOLDEN-RELEASE-GATE](evaluations/GOLDEN-RELEASE-GATE.md)). V-05 이후 |
| V-08 | P2 | DONE | Frontend 테스트. `apps/frontend`에 test 스크립트가 없다. 최소 smoke test를 추가하고 `frontend-checks.yml`에서 실행한다. 2026-12-02: `npm test`(vitest 5.1.0·jsdom 31.0.0, 정확한 버전 고정) — 실제 엔트리 마운트 시 역할 로그인 화면·API 미호출, 로그인 callback state 불일치 거절·토큰 교환 미호출, `api()`의 Bearer 헤더·401 세션 만료 신호·오류 code 노출 5개. CI `frontend-checks`가 build 뒤 실행 |
| V-09 | P1 | DONE | 사내 체크리스트 원문으로 후보 추출. 원문(`policies-local/cloud-security-checklist.md`, 2026-12-01 로컬 저장, 서비스 사용자가 전달)을 ISMS-P와 같은 방식으로 넣어 후보를 찾는다: 운영 파서(Markdown)로 정규화한 문서에서 운영 후보 추출기(Bedrock)로 Control·Rule 후보를 얻고, 업로드·S3·승인 경로 없이 로컬에서 먼저 확인한다. 완료 기준: ① 정규화 결과 `READY`(2026-12-01 로컬 확인: `markdown-parser` 1.1.0, 경고 없음, 단위 200개) ② 후보 추출이 chunk 실패 없이 끝나고 후보 수·분류 분포·지연·토큰을 기록(원문·응답 문장은 기록하지 않음) ③ 후보를 현재 사람이 만든 Rule 16개(`fixtures/rules/`, 업로드 경로 이전의 초기 seed)와 항목·통제 단위로 비교한 결과 기록 ④ 기록된 digest와 어긋난 곳(`part2/4.2-A`, 파일 전체)의 처리 방식 결정. 16개를 후보로 대체할지는 ③ 결과를 보고 따로 정한다(Rule ID가 약 55개 파일, 프로필 2개, F-01 측정에 묶여 있음). ISMS-P 인증기준 쪽은 원문이 있고 `build_isms_p_baseline.py --check`가 통과한다. 2026-12-02: ②③ 확인 — 후보 139개, chunk 실패 0, seed 16개 중 14개 같은 항목·같은 Control([worklog](worklogs/2026-12-02.md#v-09-사내-체크리스트-원문-후보-추출)). ④ 기록 digest를 현재 원문 기준으로 갱신(Rule 버전 유지, `--verify` 117/117). 16개는 유지(사용자 결정). 새 후보 Control 3개는 계정 단위 Rule로 추가해 `profile-multiresource-baseline` v2(18 Rule)를 만들었다 |
| V-10 | P1 | DONE | 공통 태그. CloudFormation 스택과 customer-demo `default_tags`가 `Owner`·`Project`·`Layer`를 붙이고, `Owner` 값은 파라미터·GitHub Variable로 받는다([DEC-0030](DECISIONS.md#dec-0030)). 2026-12-01 sandbox 스택 4개와 workload 버킷의 태그, AWS Resource Groups Tagging API의 계층별 조회를 확인했다([worklog](worklogs/2026-12-01.md#v-12-workload-teardown과-기준선-복원)). |
| V-11 | P1 | DONE | 재실행 가능한 bootstrap. 빈 계정에서 `platform-bootstrap` → Foundation 배포 → 고객 onboarding(state 버킷·lock 테이블·Plan/Apply/read Role) 순서를 스크립트 하나로 실행하고, 이미 있으면 건너뛴다. 고객 onboarding은 지금 수동 체크리스트이므로 CloudFormation 템플릿으로 만들어 실제 고객 온보딩 키트로도 쓴다. V-10 이후. 2026-11-23 코드 반영(`workload-onboarding.yaml`, customer-demo `onboarding/workload-policy.yaml`, `scripts/sandbox-bootstrap.sh`, 잔존 Foundation 리소스 삭제 `recover-foundation`), 빈 계정 실행 확인은 V-03에서. 2026-11-30 Govlens 리소스가 없던 개인 계정(V-02)에서 platform → foundation → customer 순서로 완주, 재실행 시 변경 없는 스택은 건너뜀(`No changes to deploy`)([worklog](worklogs/2026-11-30.md)) |
| V-12 | P1 | DONE | 저장된 삭제 plan을 보호된 workflow에서 적용해 sandbox S3 리소스 5개를 지웠다. state lineage·잠금 테이블·Foundation·onboarding이 유지됐다. 고정 태그 `sandbox-s3-baseline-v1`로 리소스 5개와 비준수 기준선을 복원했다. [RUNBOOK §9.4](RUNBOOK.md#94-sandbox-workload-teardown과-기준선-복원), [검증](worklogs/2026-12-01.md#v-12-workload-teardown과-기준선-복원). |
| V-13 | P1 | DONE | 고객 GitHub·교차 계정 연동 결정. ① GitHub App 권한 ② installation token 발급 ③ 고객 계정이 분리될 때 External ID를 플랫폼이 읽는 방법을 정하고 ADR-0019 §6·런북·PLATFORM_DEPLOYMENT를 맞춘다. 2026-11-30 [ADR-0028](adr/ADR-0028-github-app-scope-and-external-id-ownership.md)(DEC-0032)로 결정: App은 Contents·PR·Actions write(Workflows 없음), Worker가 저장된 App 자격으로 저장소 하나·용도 하나 token 발급(기존 구현 유지·범위 축소 추가), External ID는 플랫폼이 만들고 onboarding은 파라미터로 받음. sandbox onboarding 스택 갱신 확인([worklog](worklogs/2026-11-30.md)). 실제 GitHub에서 세 용도 허가 확인은 V-05. 2026-11-30 ③은 [ADR-0029](adr/ADR-0029-no-external-id-in-customer-deployed-platform.md)(DEC-0034)로 대체: 고객 계정 배포형이라 External ID를 두지 않는다. |
| V-14 | P1 | DONE | 보호된 고객 apply workflow의 완료 Event와 Worker의 GitHub 종료 검증을 확인했다. Sandbox에서 운영자 개입 없이 `APPLY → POST_DEPLOY_VERIFICATION`으로 넘어갔다. [검증 기록](worklogs/2026-12-01.md#v-05v-14-sandbox-e2e) |
| V-15 | P1 | DONE | 승인 대상 리소스가 없을 때 평가가 죽지 않는다. 수정 전에는 Actual read의 `AwsResourceNotFoundError`가 `AssessmentInputCollector`에서 그대로 올라가 Lambda가 실패하고 SQS 재시도·DLQ로 간다. 리소스 없음을 관점별로 어떻게 판정할지(실제 리소스 근거 부족, DRIFT는 IaC 선언 대비 부재) 정하고([ADR-0024](adr/ADR-0024-scoring-boundary-by-meaning.md)) 구현한다 | 2026-12-01 [DEC-0038](DECISIONS.md#dec-0038): AWS_ACTUAL은 미판정, DRIFT는 IaC 대비 FAIL로 구현하고 단위 테스트를 통과했다. 사용자가 sandbox 라이브 확인 성공을 알렸다.
| V-16 | P1 | DONE | 평가 근거 참조 오류. 2026-12-01 F-10에서 처리했다. Terraform 주소를 근거로 적으면 파일 locator로 바꾸고, 버킷 정책 제한·TLS 전용은 코드 술어로 판정하며, Assessment 모델을 Haiku 5.5로 바꿨다(측정 계약 위반 0). 라이브 확인은 V-05 |

## 관측

[DESIGN Observability](DESIGN.md#observability)에 적힌 관측 중 2026-11-23에는 Artifact 버킷 CloudTrail과 정책 추출 DLQ 알람 1개뿐이었다. 2026-12-01에 O-01 구조화 로그와 O-02 핵심 알람 코드를 추가했고 라이브 확인이 남아 있다.

| ID | 우선순위 | 상태 | 작업 / 완료 기준 |
| --- | --- | --- | --- |
| O-01 | P1 | IN PROGRESS | 구조화 로그와 상관 키. API·Worker Lambda 로그가 JSON이고 `request_id`·`job_id`·`assessment_id`·`rule_id`를 담는다. Prompt·정책 원문·IaC 전체는 로그에 남지 않는다(테스트로 고정). Lambda LogGroup을 CloudFormation으로 만들고 보관 기간을 명시한다 | 2026-12-01 구현: `packages/common/structured_logging.py`(JSON·상관 키·`extra=` 필드 미출력·메시지 길이 제한), 핸들러 7개와 Assessment Runner·Worker 연결, Lambda 8개의 LogGroup(`LogRetentionDays`, 기본 30일)·`LoggingConfig`. 단위·보안 테스트 통과. 남은 것: Foundation 재배포 뒤 Logs Insights에서 `request_id` 하나로 API → Worker 로그를 따라가는지 라이브 확인
| O-02 | P1 | IN PROGRESS | 핵심 알람. Assessment·Remediation·Deployment DLQ depth, Queue 최고 대기 시간, Worker Lambda 오류·throttle 알람이 있고 SNS로 알린다([ADR-0013](adr/ADR-0013-sqs-resumable-worker-execution.md) Consequences). `cfn-lint`·보안 테스트 통과 | 2026-12-01 구현: SNS 토픽(`OperationsAlarmTopic`, 이메일 구독은 선택), DLQ 깊이 4·큐 최고 대기 시간(30분) 4·Worker 오류 4·throttle 4 알람(정책 추출 포함)과 기존 정책 추출 DLQ 알람의 SNS 연결, 실행 Role의 SNS 권한. cfn-lint·보안 테스트 통과. 남은 것: bootstrap-roles → Foundation 재배포 뒤 이메일 구독 확인과 실제 알람 발송 확인
| O-03 | P2 | TODO | 평가·모델 지표. 역할별 Bedrock 호출 수·입출력 토큰·지연, 판정 분포(`decided_by`별), `EXECUTION_ERROR`, checkpoint 재개 횟수가 CloudWatch 메트릭(EMF)으로 남는다 |
| O-04 | P2 | TODO | 분산 추적. API Gateway·Lambda에 X-Ray를 켜고 Bedrock·GitHub·AWS Resource Tool 호출이 하위 구간으로 보인다. 요청 하나를 API → Queue → Worker까지 따라갈 수 있다 |
| O-05 | P2 | TODO | 데모 관측 live source. `DemoRunMetricsSource`에 CloudWatch·CloudTrail·Cost Explorer 어댑터를 주입해 `GET /deployments/{id}/observability`가 404가 아니라 일곱 항목을 반환한다(값이 없으면 게이트 미충족, fail-closed) ([ADR-0021](adr/ADR-0021-demo-and-release-readiness-gate.md) §3). O-03 이후 |

## 선행 관계

- 다음 작업 순서(2026-11-30 사용자 지정): D-06 → F-08 → F-09 → F-10. 2026-12-01에 모두 DONE. onboarding·기준선 v4·Foundation 변경은 V-03에서 라이브 반영했다. 배포 후 동작 확인은 V-05에서 한다.
- V-10 → V-11 → D-03(1단계) → V-03 → V-04 → V-05 → V-07, V-12는 V-05 전에 둔다
- O-03 → O-05 → F-04, O-05 → V-07(release gate 관측·비용 기록).
- F-01·V-05 → F-05 → F-06.
