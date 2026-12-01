# Govlens 변경 이력

사용자에게 의미 있는 제품 요구사항과 프로젝트 문서·구조의 변경을 날짜별로 기록한다.

## 2026-12-01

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
