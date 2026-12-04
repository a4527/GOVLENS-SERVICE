# Govlens 포트폴리오 상세 목차 (초안)

작성 2026-12-02. 참고 구조: AWS-MIGRATION `docs/assets/aws-migration.html`(16장, 수치마다 출처, 상태 배지).
결과물: `docs/assets/govlens.html` 한 파일(그림 포함). 이 문서는 무엇을 어디에 쓸지 정하는 설계도다.

## 0. 원칙

- **대상 독자 셋**: 클라우드 엔지니어(CE)·솔루션 아키텍트(SA)·DevOps 엔지니어(DO). 각 장 제목 옆에 어떤 직무에 답하는지 태그를 단다.
- **수치는 전부 실측과 출처 링크**(worklog·evaluations·PR). 추정은 "추정"이라고 쓴다.
- **상태 배지 4종**(참고 페이지와 동일): `완료` · `실제 환경에서 확인` · `미실행` · `알고 감수한 한계`.
- **빈 칸은 숨기지 않는다**: 아직 없는 수치는 `미실행` 배지로 남기고, 그 칸을 채우는 일이 다음 작업이 된다(부록 B).
- **식별자 제외**: 계정 ID·ARN·버킷 이름·이메일·리소스 ID는 쓰지 않는다(공개 페이지).

## 직무 역량 → 장 대응표

| 역량 | CE | SA | DO | 장 |
| --- | :-: | :-: | :-: | --- |
| 서버리스 설계(Lambda·SQS·DynamoDB·S3·API GW·Cognito·CloudFront) | ● | ● | | 03, 04 |
| 계정 경계·교차 계정 읽기 전용 접근 | ● | ● | | 03, 10 |
| 요구사항 → 설계 결정(ADR 31개·DEC 9개) | | ● | | 02, 04, 06 |
| 생성형 AI 통합 설계(Bedrock, 모델 선정, 판정 경계) | | ● | ● | 06, 07, 12 |
| IaC(CloudFormation 5 스택 + 고객 Terraform) | ● | | ● | 08 |
| CI/CD·승인 게이트·OIDC·GitOps 조치 | | | ● | 05, 09 |
| 보안(최소 권한, 비밀값, 데이터 최소화, 감사) | ● | ● | ● | 10 |
| 관측(로그·지표·추적·알람) | ● | | ● | 11 |
| 신뢰성(재시도·DLQ·멱등·실패 표시) | ● | ● | ● | 13 |
| 비용 설계·측정 | ● | ● | | 14 |
| 품질 측정·회귀 테스트 | | ● | ● | 12, 15 |
| 운영 절차·teardown/복원 | ● | | ● | 16 |
| 문서화·의사결정 기록 | | ● | ● | 04, 18 |

---

## 01 한눈에 보기 (전 직무)

목적: 30초 안에 "무엇을 만들었고 무엇을 증명했나"를 보여 준다.

- 한 줄 소개: 사내 정책·ISMS-P 기준으로 Terraform 코드와 실제 AWS를 함께 평가하고, 위반을 Terraform PR로 고쳐 사람 승인 뒤 적용·재평가까지 잇는 고객 계정 배포형 거버넌스 플랫폼.
- 핵심 수치 카드(후보, 모두 실측):

| 카드 | 값 | 출처 |
| --- | --- | --- |
| 폐루프 라이브 E2E | 조치 PR → plan → 승인 2회 → apply → 자동 재평가 126/126 | worklog 12-01 V-05/V-14 |
| AI 판정(IaC) 정확도 | 6개 모델 비교, 0.41(이전) → **0.94**(Haiku 5.5), 37 Case × 5 | model-reselection §7 |
| 조치 패치 해결률 | **0.98**(Sonnet 5.5), 회귀 0, `terraform validate` 실패 0 | 같은 문서 |
| 점수 경계 라이브 | 코드 판정 14/14, AI 판정 9/10 → 수정 후 10/10, 반복 일치 1.0 | score-boundary-20261202-live |
| 리소스 Golden | EC2·RDS·ALB 27 좌표 × 5회 전부 통과 | resource-golden-20261201 |
| 모델 탐색 규모 | Bedrock 45개 모델 × 6 Case × 5회 = 1,350 호출 | BEDROCK_MODEL_SELECTION |
| 정책 원문 → 후보 | 사내 체크리스트 → 후보 139개, 사람이 만든 seed 16개 중 14개 일치 | checklist-candidates-20261202 |
| 자동 판정 범위 | ISMS-P 기준선 Rule 125개 중 자동 판정 21 통제(계정 단위 7 포함) | ADR-0030, PROGRESS |
| 운영 알람 | 16개(DLQ·대기 시간·오류·throttle) → SNS, 발송 확인 | worklog 12-02 O-02 |
| 배포 | main 병합 → 자동 배포 → 승인 2단계 → 스택 갱신 성공 | worklog 12-02 D-07 |
| 테스트 | unit 1,730 · contract 248 · integration 23 · security 134 | 12-02 |

- 두 번째 표 "지표 · 결과 · 의미"(참고 페이지 형식): 예) "위반을 통과로 본 경우 0건 → AI 오류가 위험한 방향으로 나지 않는다".

## 02 문제 정의와 제약 (SA)

- **문제**: 보안 정책은 문서(사내 규정·ISMS-P)로, 인프라는 Terraform으로, 실제 상태는 AWS에 있다. 셋이 어긋나도 사람이 눈으로 대조한다. 기존 도구(Config Rules·Security Hub)는 실제 상태만 보고, 사내 정책 문언과 IaC 수정까지 잇지 않는다.
- **목표**: 세 관점(IaC·실제·Drift)을 같은 `리소스 × Rule` 단위로 평가 → 근거 → 조치 PR → 승인 → 적용 → 재평가.
- **제약과 설계 영향 표**:

| 제약 | 설계에 준 영향 |
| --- | --- |
| 고객 데이터가 밖으로 나가면 안 됨 | 고객 계정 배포형(ADR-0008), 고객 계정은 읽기 전용 Role만(ADR-0029) |
| AI 판단을 그대로 믿을 수 없음 | 사실은 코드, 해석만 AI(ADR-0002·0024), 승인된 Rule·Profile만 사용 |
| 인프라 변경은 사람이 책임 | 승인 없이는 apply 불가(ADR-0007·0019) |
| 개인 AWS 계정 하나, 비용 | 플랫폼 Foundation 유지 + 고객 workload 매일 삭제(DEC-0030) |
| 무료 GitHub 플랜 | 보호 Environment 승인자를 쓰려고 고객 저장소 public 유지 |
| 팀(4역할) → 1인 운영 전환 | main + 작업 브랜치 PR, 문서·작업 목록 재편(DEC-0028) |

- **진행 단계 표**: 팀 기간 M0–M4(2026-08~11, archive) → 개인 전환(11-23) → sandbox 재구성(11-27~30) → 라이브 E2E(11-30~12-01) → 모델 재선정·판정 경계(12-01) → 관측·신뢰성(12-02).

## 03 아키텍처 (CE·SA)

- **구조 그림**(`architecture.svg`, 공식 AWS4 아이콘) + 번호 배지 1~5 설명(참고 페이지처럼 번호별 한 줄).
- **구성 요소 표**: 역할 · AWS 서비스 · 선택 이유.
  - 진입: CloudFront + S3(SPA), API Gateway HTTP API(라우트 33개), Cognito(Admin/User 그룹)
  - 실행: Lambda 8개(API, Worker 4종: Assessment·Remediation·Deployment·Policy Extraction, Outbox Sweeper, apply 완료 수신 등), SQS 8개(작업 큐 + DLQ)
  - 상태: DynamoDB(Job·Finding·Rule·Profile, GSI), S3 Artifact store(내용 주소 기반)
  - AI: Bedrock(역할별 Model Profile), Policy Context Tool(RAG 없이 승인 Rule만 문맥으로)
  - 외부: GitHub App(PR), GitHub Actions(OIDC, plan/apply), EventBridge(apply 완료 Event)
- **계정·계층 그림**: 플랫폼 계층(bootstrap → Foundation, 유지) / 고객 계층(onboarding: state 버킷·lock 테이블·Plan/Apply/read Role, 유지) / workload(S3, 선택적 EC2·RDS·ALB, 매일 삭제).
- **배포 경로 그림**(`deployment-path.svg`), **런타임 보안 그림**(`runtime-security.svg`).
- 구성 값 · 이유 표(리전 us-east-1, 큐별 maxReceiveCount 4, 대기 시간 알람 30분 등).

## 04 기술 선택과 대안 (SA)

표 형식: 영역 · 선택 · 이유 · 고려한 대안(버린 이유).

| 영역 | 선택 | 버린 대안 |
| --- | --- | --- |
| 워크플로 실행 | Lambda + SQS 재개형 Worker(ADR-0005·0013) | Step Functions, 장기 실행 컨테이너 |
| 에이전트 구조 | 일반 Python, 그래프 엔진 없음(DEC-0029·0035) | LangGraph(Layer 크기, 상태 이중 관리) |
| 정책 지식 | 승인 Rule을 문맥에 직접(ADR-0004) | RAG·Vector DB·Knowledge Base(근거 추적 어려움) |
| 저장 | DynamoDB + 내용 주소 S3(ADR-0006) | RDS(상시 비용) |
| 모델 | 역할별 Profile, 측정으로 선정(ADR-0012) | 단일 모델 |
| 고객 접근 | 고객 계정 read Role, External ID 없음(ADR-0029) | 플랫폼 계정에서 교차 계정 + External ID(ADR-0028 → 대체) |
| IaC | 플랫폼 CloudFormation / 고객 Terraform | 전부 Terraform(고객 쪽 도구 강요 회피) |
| 배포 | GitHub Actions + OIDC + Environment 승인 | CodePipeline |
| ISMS-P | 운영자 기준선으로 게시(ADR-0026) | 고객이 직접 업로드 |

- **결정 기록 타임라인**: ADR 31개·DEC 9개 중 "뒤집힌 결정" 3~4개를 이야기로(External ID 도입 → 제거, LangGraph 제안 → 미도입, 점수 앵커 → 의미 경계, 사용자별 Profile → 평가 시 선택). SA 차별점: 결정을 바꾼 이유가 기록돼 있다.

## 05 폐루프 End-to-End 흐름 (전 직무)

- 시나리오 그림 0~5(`scenario-*.svg`): 정책 등록 → 자연어 요청 → 평가 → 조치 → 배포(plan/apply) → 배포 후 검증.
- 단계별 표: 단계 · 누가 · 무엇을 읽고 쓰나(DynamoDB·S3) · 사람 개입 지점.
- **실제 실행 기록**(V-05/V-14): 위반 기준선 → 평가 → Finding → Sonnet이 PR 생성(공개 차단 4 플래그만) → 사용자 병합 → plan `0 add, 1 change` → 승인 2회 → apply → 완료 Event → 자동 재평가 126/126.
- **실패할 때** 표: 리소스 없음(DEC-0038), 3회 실패(DEC-0039), Lambda 중단, 추출 15분 초과, 모델이 허용 밖 근거 인용.

## 06 AI 판정 경계 설계 ★ 차별점 (SA·DO)

이 프로젝트의 핵심. "AI를 어디까지 믿는가"를 설계로 푼 기록.

- **사실·해석·모름**(ADR-0024): 값으로 확정되는 건 코드 술어(`NO_PUBLIC_INGRESS`, `ALL_IN` 등), 문언 해석이 필요한 것만 모델, 근거가 없으면 PASS가 아닌 미판정.
- **판정 순서 그림**: 근거 게이트 → 결정적 판정 → 모델 → 근거 인용 검증 → Coverage(코드 계산).
- **점수는 판정의 재진술**(PASS 100 / FAIL 0): 연속 점수를 버린 이유(score-validity-20260905).
- **AI가 고를 수 있는 것과 없는 것** 표: Rule·Severity·대상은 승인된 것만, AI는 status·rationale·허용된 근거 부분집합만.
- **정책 원문 → Rule**(ADR-0023·0025): 원문 → 후보 → 사람 승인 → 게시. 추출 실패 단위는 "보이는 미완료"로.
- **사례**: 버킷 정책 판정을 AI → 코드로 옮김(F-10), Terraform 주소 근거를 파일 locator로 정규화, EC2 공인 IP 없음을 코드가 명시(V-06).

## 07 모델 선정과 재선정 (SA·DO)

- 1차(2026-08~09): Bedrock 45개 모델 × 6 Case × 5회 = 1,350 호출, 역할별 후보.
- 재선정(2026-12-01, F-08): 역할 4개(평가·대화·조치·정책 추출)별 표 — 정확도·FN/FP·계약 위반·반복 일치·지연.
- 최종 배정: 평가·Parent·정책 추출 = Haiku 5.5, 조치 = Sonnet 5.5. 비용·지연과의 교환(입력 토큰 3천 → 2.2만).
- "모델 교체는 재측정과 승인 없이는 안 된다"는 운영 규칙(PRD).

## 08 IaC (CE·DO)

- **플랫폼 CloudFormation 5 스택**: bootstrap(OIDC Provider·배포 Role·아티팩트 버킷) → bootstrap-roles → foundation(리소스 146개) → frontend-spa, 고객 workload-onboarding(state 버킷·lock 테이블·Role 3개).
- **재실행 가능한 bootstrap**(V-11): 빈 계정에서 스크립트 하나, 있으면 건너뜀.
- **고객 Terraform**: S3 기준선 + `enable_multiresource`로 EC2·RDS·ALB·VPC(비용 때문에 기본 꺼짐).
- **teardown/복원**(V-12): 저장된 삭제 plan을 보호 workflow로 적용, 고정 태그로 비준수 기준선 복원.
- 검사: cfn-lint, 보안 테스트(템플릿 정책 검사), Terraform validate.
- 공통 태그 `Owner`·`Project`·`Layer`(V-10).

## 09 CI/CD와 배포 통제 (DO)

- **플랫폼 저장소 workflow 9개** 표: python-checks, frontend-checks, cloudformation-checks, secret-scan(gitleaks), validate-pr-source(브랜치 이름 규칙), lambda-package, deploy-platform-foundation, deploy-on-main, deploy-frontend.
- **자동 배포**(D-07, DEC-0040): 바뀐 경로로 배포 여부 판단, 연속 병합 직렬화, 두 Environment 승인. 첫 실행 실패(secret 미전달) → `secrets: inherit` 수정 → 성공까지의 기록.
- **고객 저장소**: terraform-plan → 저장된 plan hash 재검증 → 보호 Environment 승인 → apply → 완료 Event.
- **GitOps식 조치**: AI가 직접 바꾸지 않고 PR을 연다. GitHub App 최소 권한, token 범위(ADR-0028).
- 로컬 Git 훅: 비밀값 차단, 파일 이름 검사.

## 10 보안 (전 직무)

- 위협 · 통제 표: 교차 고객 접근(테넌트 격리, ADR-0014), 과도 권한(read Role 액션 목록), AI 프롬프트로 데이터 유출(전달 필드 화이트리스트 — EC2 UserData·태그·키 미전달), 비밀값(Secrets Manager, state·로그에 없음), 무단 변경(승인 게이트), 감사(Artifact 접근 감사, 실행 이력).
- **External ID 결정 번복**(ADR-0028 → 0029)을 사례로.
- 로그·추적·지표에 고객·리소스·Rule 식별자나 문서 내용 없음(O-01~O-04).
- 보안 테스트 134개가 무엇을 막나(예: 어댑터 경계, 템플릿 권한).

## 11 관측: 로그·지표·추적·알람 (CE·DO)

- 구조화 로그 + API 요청 한 줄 로그(route·상태·소요·작업 번호) → 작업 번호로 Worker 로그까지.
- X-Ray: API → SQS → Worker 링크, Bedrock·GitHub·AWS API 구간별 시간.
- 지표: 역할별 AI 호출 수·지연·토큰, 관점·판정·판정 주체별 결과 수, 재배달 횟수.
- 알람 16개 표: 무엇을 · 왜 · 임계값.
- 대시보드 캡처 `완료`(A16). "관측 데이터로 문제 찾기": 보는 순서 6단계 + 실무 점검표 15항목 + 사례 9개(API 지연·수정 후, 큐 대기 시간, SNS 구독 소멸, 대시보드 배포 실패, 감사 이력 503, 메모리 98%, 로그 양, plan 승인 5분 제한, 재추출 재시도). 사례마다 눈에 띈 것 → 지표 → 로그 → X-Ray → 원인 → 판단 순서로 쓴다(A16–A33).

## 12 품질 측정 ★ 차별점 (SA·DO)

- 측정 도구 표: 반복 일치 측정, 점수 경계, Golden release gate, 리소스 Golden, 모델 재측정, 정책 추출 비교.
- 결과 요약 + 각 원본 링크.
- **측정이 찾아낸 것**: 9월 정확도 21/24 → 경계 재설정 → 12월 10/10. 오류가 한 방향(준수를 미판정)으로만 남도록 설계.
- V-07(출시 게이트) `미실행` 배지와 이유.

## 13 신뢰성과 회복력 (CE·SA·DO)

- 재시도·DLQ·Outbox Sweeper(1분), 배달 횟수로 실패 확정(DEC-0039), revision 조건부 쓰기(경합 방지), 멱등.
- 상태 전이 그림: QUEUED → RUNNING → COMPLETED / FAILED.
- 리소스 없음(V-15), 추출 15분 대기 처리.
- **장애 주입 실측** `미실행`: Worker 강제 실패 → FAILED 전환 시간, DLQ 알람 도착 시간(V-17 라이브 확인과 겹침).

## 14 비용 (CE·SA)

- 설계 비용 표(정가): 쉬는 동안 고정비(대부분 0에 가까운 서버리스) vs 실행 시 변동비.
- 평가 1회 AI 비용: 토큰 지표(O-03)로 계산 `미실행`.
- 실제 청구 금액(Cost Explorer) `미실행`.
- 비용 결정: workload 매일 삭제, EC2·RDS·ALB 기본 꺼짐, RDS 대신 DynamoDB, 역할별 모델(비싼 Sonnet은 조치에만).

## 15 검증 전략과 결과 (DO)

- 테스트 피라미드: unit 1,730 / contract 248 / integration 23 / security 134 + 프론트 빌드.
- 계약 fixture(ADR-0009), Golden Dataset, 라이브 E2E.
- "fixture 통과"와 "실제 환경 확인"을 구분해 기록하는 규칙.

## 16 운영 절차 (CE·DO)

- 구성 순서(RUNBOOK §0): bootstrap → Foundation → onboarding → GitHub App → 기준선 게시.
- 매일 teardown/복원, 데모 기준선 태그.
- 장애 대응: DLQ 알람 → 추적 → 재요청.
- 문서 체계: PRD·DESIGN·DECISIONS·TASKS·PROGRESS·RUNBOOK·worklog(날짜별).

## 17 찾아 고친 결함 (전 직무)

참고 페이지의 "검증으로 찾아 고친 결함 N건"과 같은 형식: 증상 · 원인 · 고친 것 · 출처.

- 후보(최소 10건): 리소스 없으면 평가 실패(V-15), 성공 Job이 QUEUED로 남음(V-19), DLQ 작업이 "진행 중"으로 남음(V-17), OIDC immutable subject로 Foundation 배포 실패, 자동 배포 secret 미전달, 정책 업로드 CORS "Failed to fetch", 모델의 허용 밖 근거 인용(F-10), Policy Q&A 문맥 앞 40개만(F-10), EC2 공인 IP 판단 보류(V-06), 실행 이력 누락·페이지 이동, apply 완료 신호 생산자 없음(V-14), 팀 기간 결함(archive에서 선별).

## 18 한계와 다음 단계 (SA)

- 알고 감수한 한계: 단일 계정, 단일 리전, 긴 정책 문서 150KB 한계(V-18), EC2·RDS·ALB 라이브 평가 미실행, 출시 게이트 미실측, 대상 리소스 4종.
- 다음 단계: O-05(관측·비용 live), F-05(IAM 평가), V-07, 멀티 계정.

## 19 증빙과 화면 캡처

- 콘솔: 로그인, 평가 결과, Finding 근거, 조치 Diff, 승인, 배포 전후 비교, 감사 이력, 정책 업로드·후보.
- GitHub: AI가 연 조치 PR, plan 결과, Environment 승인 화면, 자동 배포 실행.
- AWS: 알람, X-Ray 추적, 지표.
- 측정 원본 링크 목록.

---

## 부록 A. 출처 지도

| 장 | 주 출처 |
| --- | --- |
| 01·12 | `docs/evaluations/**`, worklogs |
| 03 | `docs/DESIGN.md`, `docs/design/architecture/*.svg`, `infrastructure/cloudformation/*` |
| 04·06 | `docs/adr/*`, `docs/DECISIONS.md` |
| 05·17 | `docs/worklogs/2026-11-30.md`, `2026-12-01.md`, `2026-12-02.md`, archive |
| 08·09·16 | `docs/RUNBOOK.md`, `.github/workflows/*`, customer-demo |
| 10·11 | `docs/DESIGN.md` Security, worklogs O-01~O-04 |

## 부록 B. 채우면서 생기는 작업(검증 포함)

| 빈 칸 | 장 | 할 일 | 연결 작업 |
| --- | --- | --- | --- |
| 장애 주입 실측 | 13 | Worker 강제 실패 → FAILED 시간, 알람 도착 시간 | V-17 |
| 조치 Job 완료 확인 | 05·13 | 조치 Job `COMPLETED` 라이브 | V-19 |
| 평가 1회 비용·월 청구 | 14 | 토큰 지표·Cost Explorer | O-05 |
| 관측 화면 실제 값 | 11·19 | 배포 상세 7개 항목 | O-05, F-04 |
| 대시보드·추적 캡처 | 11·19 | CloudWatch 대시보드 만들고 캡처 | 완료(2026-12-04, A16–A33) |
| EC2·RDS·ALB 라이브 평가 | 05·12 | 켜서 평가하고 바로 삭제 | 새 작업 |
| 출시 게이트 | 12 | snapshot 도구·producer 정비 | V-07 |
| 화면 캡처 | 19 | 콘솔·GitHub·AWS | 새 작업 |
