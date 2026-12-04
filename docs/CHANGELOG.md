# Govlens 변경 이력

사용자에게 의미 있는 제품 요구사항과 프로젝트 문서·구조의 변경을 날짜별로 기록한다.

## 2026-12-04

- 포트폴리오 11장에 "관측 데이터로 문제 찾기"를 더했다. 대시보드 → 로그 → X-Ray → 설정·코드 순서로 2주치 운영 데이터를 점검한 표와, 실제로 찾은 사례 9개(API 지연과 수정 후 측정, 큐 대기 시간, 알람 메일 구독 소멸, 대시보드 배포 실패, 감사 이력 503, 메모리 98%, 로그 양, plan 승인 5분 제한, 재추출 재시도)를 콘솔 캡처 19장과 함께 실었다.
- 운영 대시보드를 추가했다. CloudWatch 콘솔에서 대시보드 하나를 열면 알람 16개 상태, Lambda 실패·throttle 횟수, 큐 대기 시간·DLQ, API Gateway 4xx·5xx, Bedrock 호출·오류가 한 화면에 보인다. 이미 배포된 계정은 bootstrap 스택을 먼저 다시 배포해야 한다. (O-06)
- 알람 16개와 SNS 알림, X-Ray 추적, AWS 기본 지표와 Govlens 지표를 그림 한 장으로 정리해 DESIGN Observability에 붙였다.
- API Runtime(Lambda `api`) 하나가 배포로 만들어지고, API Gateway로 연결되고, 요청을 처리하며 어떤 로그를 언제 남기는지 그림 한 장으로 정리해 DESIGN Observability에 붙였다.
- 고객사 첫 세팅 흐름을 그림 한 장으로 그렸다. 이미 리소스가 있는 계정을 연결할 때의 Terraform 권한 정책·연결 스택·기존 state 옮기기를 자세히 담고 RUNBOOK §6.8에 붙였다.

## 2026-12-03

- 로그 내보내기를 하나도 켜지 않은 RDS가 "판단 불가" 대신 "위반"으로 판정된다. AWS가 그 항목을 응답에서 빼던 것을 코드가 "없음"으로 적는다. (V-21)
- 데모 고객 workload에 EC2·RDS·ALB를 띄우고 평가 대상을 네 종류로 넓혔다. 보안 그룹 대상 Rule이 평가되지 않는 것을 찾아 할 일로 올렸다. (F-13)

## 2026-12-02

- 감사 이력 화면이 503으로 열리지 않던 문제를 고쳤다. 조치 결정 기록에 기록 번호가 빠져 있었다. 기존 기록도 그대로 보인다. (V-20)
- 공인 IP가 없는 EC2를 평가가 "판단 보류" 대신 "통과"로 판정한다. AWS에서 읽을 때 공인 IP 목록을 코드가 정리해 넣어, 없으면 "없음"이 분명히 보인다. 점수 경계 라이브 측정(V-06)에서 찾았다.
- 콘솔 정책 업로드: 업로드 직후 문서 목록이 갱신되고, 후보 추출을 최대 15분까지 기다린다. 그 안에 끝나지 않으면 "실패"가 아니라 "진행 중"으로 안내한다. 파일이 올라가지 않은 문서(`UPLOAD_PENDING`)에는 조회 버튼 대신 다시 업로드하라는 안내를 보여 준다. 후보를 자동 평가·수동 검토별로 한 번에 장바구니에 담고 뺄 수 있다.
- 플랫폼 Lambda 코드나 인프라가 바뀐 PR이 main에 합쳐지면 배포가 자동으로 시작된다. AWS 반영 전 두 번의 승인은 그대로다. (D-07, [DEC-0040](DECISIONS.md#dec-0040))
- 콘솔에서 정책 문서를 올릴 때 "Failed to fetch"로 실패하던 문제를 고쳤다. 업로드 버킷이 콘솔 주소에서 오는 PUT만 허용한다(CORS).
- API가 요청마다 한 줄 로그(route·상태·소요 시간·만든 작업 번호)를 남겨, 작업 번호로 Worker 로그까지 이어 볼 수 있다. 큐로 보내는 메시지에 추적 정보를 실어 X-Ray에서 API와 Worker 추적이 링크된다. 알람 메일 구독 주소를 배포 변수로 설정했다. (O-01, O-04, O-02)
- 성공한 평가·조치 작업은 "대기 중"으로 남지 않고 "완료"로 보인다. 배포는 배포 후 검증 평가까지 끝나면 작업이 "완료"가 된다. 배포 화면의 상태 표시는 그대로다. (V-19)
- 평가·조치·배포·정책 추출이 세 번 시도해도 실패하면 "진행 중"으로 남지 않고 "실패"로 보인다. 시도 도중 Lambda가 멈춘 경우도 같다. 실패한 정책 추출은 다시 요청하면 이어서 실행된다. (V-17, [DEC-0039](DECISIONS.md#dec-0039))
- 요청 하나가 API Lambda에서 큐를 거쳐 Worker까지 어떻게 처리됐는지 X-Ray에서 따라갈 수 있다. Bedrock·GitHub·AWS API 호출이 각각 걸린 시간과 성공·실패로 보인다. 추적에는 요청 내용·저장소 경로·문서 본문이 들어가지 않는다. 로그에 `trace_id`가 붙는다. (O-04)
- 정책 등록 흐름 그림(`scenario-0-policy-authoring.svg`)을 추가했다. 관리자 업로드 → S3 직접 업로드 → 검증·파싱 → 추출 큐 → Bedrock 후보 → 사람 승인·Profile 게시 8단계와 DynamoDB item을 표시한다.
- AI 호출 수·응답 시간·토큰을 역할(평가·대화·조치·정책 추출)별로, 평가 결과를 관점·판정·판정 주체(코드/AI)별로, 작업이 다시 배달된 횟수를 Worker별로 CloudWatch 지표에 남긴다. 지표에는 고객·리소스·Rule 식별자나 문서 내용이 들어가지 않는다. (O-03)
- 내부 코드·fixture·테스트 이름에서 팀 기간 마일스톤 번호(`m0`·`m1`·`m4`)를 뺐다. fixture 폴더는 `fixtures/synthetic/`(합성 단일 Rule 경로), `fixtures/model-profiles/`(역할별 Model Profile), `fixtures/golden/`(Golden Case), `fixtures/demo/`(데모 Coverage)로 나눴다. 평가 기록과 연결된 버전 ID는 그대로다. Golden release 보고서 출력 기본 경로가 `build/golden-release/golden-release-report.{json,md}`로 바뀌었다. (D-03, [DEC-0031](DECISIONS.md#dec-0031))
- 로컬 정책 원문을 업로드와 같은 정규화·후보 추출 경로로 처리하는 `scripts/extract_policy_candidates.py`를 추가했다. 사내 체크리스트에서 후보 139개를 뽑았고, 사람이 만든 seed Rule 16개 중 14개와 같은 항목·Control이 나왔다. 체크리스트 원문의 기록 digest를 현재 파일 기준으로 갱신했다. 후보에서 나온 계정 단위 Rule 3개(CloudTrail·IAM 비밀번호 정책·루트 액세스 키)를 추가해 `profile-multiresource-baseline`이 v2(18 Rule)가 됐다. (V-09)

## 2026-12-01

- 시나리오별 흐름 그림(`scenario-*.svg`) 왼쪽 아래에 그 시나리오가 DynamoDB에 만들고(생성)·바꾸고(변경)·읽는 item을 단계 번호와 함께 표시한다. `scripts/generate_scenario_diagrams.py`가 생성한다.
- 작업 큐의 DLQ에 메시지가 쌓이거나, 큐 대기가 30분을 넘거나, Worker Lambda가 오류·throttle을 내면 SNS 토픽으로 알린다. 이메일 구독은 배포 변수로 선택한다. (O-02)
- Lambda 로그가 JSON이고 `request_id`·`job_id`·`assessment_id`·`rule_id`를 담는다. 로그 그룹은 스택이 만들고 보관 기간(기본 30일)을 정한다. 정책 원문·Prompt·IaC 본문은 로그에 남지 않는다. (O-01)
- 승인된 리소스가 AWS 계정에 없어도 평가가 실패하지 않는다. AWS 실제 상태는 미판정으로, IaC가 선언했는데 없다는 사실은 DRIFT 불일치로 보고한다. [DEC-0038](DECISIONS.md#dec-0038)
- 콘솔이 apply 이후 재평가가 끝날 때까지 배포 상태를 계속 조회한다. 실행 화면을 다시 열면 저장된 `APPLIED` 상태를 재조회한다.
- Terraform 전체 파일을 반환하는 조치 모델의 출력 상한을 8,192 토큰으로 올렸다. 평가의 하위 결과가 많을 때 실행 이력에서 빈 응답을 반복 조회하는 횟수도 줄였다.
- 실행 이력이 빈 조회 페이지를 건너뛰어 저장된 기록을 표시한다. 평가·조치·배포 시각을 최신순으로 보여주고 25개를 넘으면 페이지 번호로 이동할 수 있다.
- 로그인한 고객은 콘솔에서 이전 평가·조치·배포를 다시 열고 배포 전후 결과를 비교할 수 있다. Admin은 이벤트 종류로 감사 이력을 조회할 수 있다.
- 초기 평가에서 S3·RDS의 명시적 Terraform 값과 승인 주소로 연결된 ALB의 로그 설정을 코드로 판정한다. 결과에 판정 출처와 Terraform 근거를 남긴다. [ADR-0031](adr/ADR-0031-initial-assessment-static-terraform.md)

- ISMS-P 기준선에서 "지원 예정"이던 기술 통제 15개 중 10개를 자동 판정한다.
  - RDS 다중 AZ와 백업 보존(7일 이상)을 판정한다. Aurora의 다중 AZ는 미판정이다.
  - 계정 단위로 root MFA, root 액세스 키, 비밀번호 정책(8자 이상, 대·소문자·숫자·특수문자), CloudTrail, GuardDuty, Inspector, KMS 키 자동 교체를 판정한다.
  - 모든 평가 대상이 계정 좌표 하나를 자동으로 갖는다. 아무것도 켜지 않은 계정은 "근거 부족"이 아니라 위반으로 나온다.
  - 기존 고객은 onboarding 스택을 갱신해야 계정 항목이 판정된다(읽기 권한 10개 추가).
  - 기준선 Profile은 v4가 됐다([ADR-0030](adr/ADR-0030-account-level-technical-controls.md)).
- S3 버킷 정책 두 항목(누구나 허용 금지, HTTPS 강제)을 AI 대신 코드가 판정한다. 거부 문장만 있는 정책을 위반으로 보던 오판이 없어지고, 해석이 필요한 정책만 AI가 본다. AI가 근거로 Terraform 블록 이름을 적어 평가가 실행 오류로 끝나던 문제도 고쳤다.
- 정책 질의응답이 Profile의 앞 40개 Rule만 보던 것을 고쳐, ISMS-P 기준선 전체를 근거로 답한다.
- 역할별 모델을 다시 재고 바꿨다. 평가·대화·정책 추출은 Claude Haiku 5.5, 조치 코드 생성은 Claude Sonnet 5.5다. 측정 정확도는 크게 올랐다(평가 채점 41% → 94%). 대신 응답이 2–3배 느리다([측정 기록 §7](evaluations/data/model-reselection-20261201.md#7-재측정과-배정-f-09f-10-반영-뒤-2026-12-01)).
- 역할별 모델을 런타임 경로로 다시 잴 수 있는 비교 도구 네 개(`scripts/compare_*_models.py`)를 추가하고 첫 측정을 기록했다. 모델 배정은 평가 규칙 점검(F-10) 뒤로 미뤘다([측정 기록](evaluations/data/model-reselection-20261201.md)).
- 자연어 진입점(Parent Orchestrator)도 LangGraph 없이 일반 Python으로 두고 LangGraph Layer를 없앴다. 런타임은 표준 라이브러리와 boto3만 쓰고, Foundation 배포에서 Layer 빌드·업로드·승인 단계와 파라미터 두 개가 빠졌다([DEC-0035](DECISIONS.md#dec-0035)).
- 쓰지 않는 파일을 정리했다. 데모 영상 VOD 스택, 두 번째 배포 런북(CloudTrail 감사 확인은 [RUNBOOK §4.3](RUNBOOK.md#43-artifact-감사-확인-선택)으로), 빈 scaffold 디렉터리, 고객 저장소의 빈 `multiresource.tf`를 지우고 `.env.example`·README를 실제 사용 값에 맞췄다. 관측 route는 남기고 미연결(404)임을 문서에 적었다.

## 2026-11-30

- 고객 read Role의 External ID를 없앴다. 플랫폼이 고객 자기 계정에 설치되고 설정된 Role ARN만 assume하므로 External ID가 막는 위험이 없다. onboarding에서 계정 간 비밀값 전달과 저장소별 Secret이 사라지고, 대상 설정에서 `aws_external_id_secret_id`가 빠졌다([ADR-0029](adr/ADR-0029-no-external-id-in-customer-deployed-platform.md)). 배포 경로·런타임 보안 그림도 맞췄다.
- 관리자가 사용자마다 Policy Profile을 지정하던 기능을 없앴다. 모든 사용자가 평가할 때 게시된 Profile 중에서 고른다. 사용자는 자기 계정에서 `email` 외의 속성(고객 값 포함)을 고칠 수 없고, 자가 가입은 꺼졌다. 첫 관리자만 CLI로 만들고 나머지는 콘솔에서 만든다([DEC-0033](DECISIONS.md#dec-0033)).
- ISMS-P 인증기준 원문(2023-10-31 세부점검항목 엑셀)을 다시 확보해 저장소의 기준선과 101개 항목 지문이 모두 맞음을 확인하고, sandbox 고객 `cust-001`에 ISMS-P 기준선을 게시했다.
- 배포 문서를 [RUNBOOK](RUNBOOK.md) 하나로 합쳤다. `docs/sandbox/`의 세 문서(workload onboarding, 플랫폼 배포, Cognito·콘솔 확인)를 고객 계정 배포형 기준으로 다시 쓰고, foundation을 `fixture`로 먼저 배포한 뒤 onboarding 후 `live`로 재배포하는 실제 순서와 고객사 준비물 표를 넣었다. `docs/design/architecture/`에는 SVG 세 장만 남기고 C4 문서 세 개를 지웠다. 배포 경로 그림은 RUNBOOK, 런타임 보안 그림과 IAM Role 표는 DESIGN Security로 옮겼다. 배포 경로 그림은 실제 고객 기준으로 GitHub 조직 1개와 AWS 계정 A(플랫폼)·B(workload)를 나눠 필요한 계정 수가 보이게 다시 그렸다.
- 개인 sandbox에 플랫폼(foundation, `fixture`)과 고객 onboarding을 배포했다. OIDC trust는 저장소 이름으로 조립하지 않고 GitHub가 실제 발급하는 subject(immutable 형식 포함)를 읽어 쓰며, Foundation 배포는 `OIDC_SUBJECT_PREFIX`가 토큰과 다르면 시작 전에 멈춘다([TROUBLESHOOTING](TROUBLESHOOTING.md)).
- GitHub App 권한을 Contents·Pull requests·Actions write로 정하고(Workflows 없음), Worker가 발급하는 token을 저장소 하나·용도 하나로 좁혔다. customer read Role의 External ID는 플랫폼이 저장소마다 만들어 보관하고 onboarding 스택은 파라미터로만 받는다([ADR-0028](adr/ADR-0028-github-app-scope-and-external-id-ownership.md)). 고객 onboarding 런북을 자격 증명·전달 방식·인계 중심으로 다시 썼다.
- 개인 sandbox의 플랫폼을 `live` 모드로 다시 배포했다. 이제 Worker가 고객 저장소(GOVLENS-CUSTOMER)와 S3 sandbox 버킷 하나를 실제로 읽고 평가한다. EC2·RDS·ALB는 매일 다시 만들어 ID가 바뀌므로 E2E 확인 뒤 범위에 넣는다.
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
