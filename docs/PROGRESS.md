# Govlens 진행 현황

마지막 갱신: 2026-12-03 · EC2·RDS·ALB workload 라이브 평가, V-21 구현, F-13 등록

현재 단계: MVP 폐루프(평가 → Finding → 조치 PR → plan → 사람 승인 → apply → 재평가)는 fixture·단위·통합 테스트로 검증했다. 2026-11-30 sandbox에서 조치 apply와 배포 후 검증 Assessment까지 실행했다. 완료 신호 자동화와 배포의 전후 비교 완료를 라이브에서 확인하는 작업이 남았다.

## 현재 작업 상태

| 작업 | 상태 | 확인된 범위와 다음 단계 |
| --- | --- | --- |
| 개인 프로젝트 전환 (D-01, V-01) | DONE | `main` + 작업 브랜치 PR로 CI 규칙 변경, 문서 구조 재편, 기준선 테스트 통과. [worklog](worklogs/2026-11-23.md) |
| 배포 이름 정리 (D-03) | DONE | 1단계(운영 이름)와 2단계(내부 코드·fixture·테스트 이름, 현행 문서·주석)를 마쳤다. 옛 이름은 기록 문서와 평가 버전 ID에만 남는다([DEC-0031](DECISIONS.md#dec-0031)). [worklog](worklogs/2026-12-02.md#d-03-2단계-내부-이름-정리) |
| 운영 계정 결정 (V-02) | DONE | 팀 sandbox 계정은 접근 불가, 개인 계정 하나에 플랫폼·고객을 함께 두고 Foundation은 유지·workload는 매일 삭제([DEC-0030](DECISIONS.md#dec-0030)) |
| 개인 계정 sandbox 구성 (V-03, V-10) | DONE | 최신 Foundation live 배포, F-09 읽기 Role 갱신, Cognito Admin 확인, ISMS-P v4 게시·재실행 완료. sandbox 4개 스택과 workload 태그 확인. [worklog](worklogs/2026-12-01.md#v-03-sandbox-갱신) |
| Sandbox workload teardown (V-12) | DONE | S3 리소스 5개 삭제·복원, state lineage·잠금 테이블·Foundation·onboarding 유지 확인. [worklog](worklogs/2026-12-01.md#v-12-workload-teardown과-기준선-복원) |
| 폐루프 라이브 E2E (V-05, V-14) | DONE | Sandbox에서 조치 PR부터 실제 apply와 자동 재평가 126/126까지 확인했다. 사용자가 E2E 완료를 확인했다. [검증 기록](worklogs/2026-12-01.md#v-05v-14-sandbox-e2e) |
| EC2/RDS/ALB Golden 및 초기 IaC 코드 판정 (F-01, F-02) | DONE | 승인 모델·rubric으로 27개 좌표를 5회씩 검증했다. [worklog](worklogs/2026-12-01.md#f-01-ec2rdsalb-golden-반복-평가) |
| 감사·실행 이력 (F-03, F-11) | DONE | 재로그인 후 이력·비교 조회와 권한 경계를 확인했다. [worklog](worklogs/2026-12-01.md#f-03f-04f-11-감사실행-이력과-관측비용-화면) |
| 관측·비용 화면 (F-04) | IN PROGRESS | UI 구현과 fixture 검증 완료, O-05 live source 대기 |
| IAM 리소스 평가 (F-05) | TODO | 선행 작업 F-01·V-05 완료 |
| 품질 실측 (V-06, V-07) | IN PROGRESS | V-06 DONE: 라이브 24 Case × 5에서 CODE 14/14, MODEL 9/10 → EC2 공인 IP 없음 명시 뒤 10/10([기록](evaluations/data/score-boundary-20261202-live.md)). V-07은 snapshot·도구 준비가 필요해 보류 |
| 관측 구현 (O-01–O-05) | IN PROGRESS | O-01 구조화 로그·API 요청 로그, O-02 알람, O-03 지표, O-04 추적(API → Worker 링크)은 2026-12-02 라이브 확인으로 DONE. O-05 데모 관측 live source만 남았다 |
| 체크리스트 원문 후보 추출 (V-09) | DONE | 운영 경로로 원문 전체에서 후보 139개를 뽑았고 seed Rule 16개 중 14개와 일치했다. 기록 digest를 현재 원문 기준으로 고쳤고, seed 16개는 유지하면서 새 후보 Control 3개(CloudTrail·IAM 비밀번호 정책·루트 액세스 키)를 Rule로 추가했다. [worklog](worklogs/2026-12-02.md#v-09-사내-체크리스트-원문-후보-추출) |
| 리소스 없음 평가 (V-15) | DONE | 승인된 리소스가 AWS에 없어도 평가가 실패하지 않고 AWS_ACTUAL은 미판정, DRIFT는 불일치로 남긴다([DEC-0038](DECISIONS.md#dec-0038)). sandbox 라이브 확인 |
| 실패한 작업의 상태 (V-17, V-19) | IN PROGRESS | 세 번 시도해도 실패하거나 시도 중 Lambda가 멈춘 작업을 Worker가 `FAILED`로 끝맺는다(코드·템플릿·테스트 완료, [DEC-0039](DECISIONS.md#dec-0039)). 성공한 평가·조치 Job과 배포 후 검증까지 끝난 배포 Job은 `COMPLETED`가 된다(V-19, 코드·테스트 완료). 둘 다 재배포 뒤 sandbox 확인이 남았다 |
| EC2·RDS·ALB 라이브 평가 (V-21, F-13) | IN PROGRESS | 2026-12-03 고객 workload 4종을 띄우고 평가 대상을 넓혀 결과 26개를 확인했다. RDS 로그 내보내기 근거 부족은 V-21로 고쳤고 재배포 뒤 확인이 남았다. 보안 그룹 Rule 3개는 평가 대상 밖이라 F-13. [worklog](worklogs/2026-12-03.md) |

사용자 지정 순서의 D-06 → F-08 → F-09 → F-10은 2026-12-01에 코드·문서로 마쳤다.

- ISMS-P 기준선은 r3/v4가 됐다. 자동 판정 항목은 21개이고 "지원 예정"은 5개다([ADR-0030](adr/ADR-0030-account-level-technical-controls.md)).
- 버킷 정책 두 Rule은 코드가 판정한다.
- 모델 배정: Assessment·Parent·Policy Authoring = Claude Haiku 5.5, Remediation = Claude Sonnet 5.5([측정 기록 §7](evaluations/data/model-reselection-20261201.md#7-재측정과-배정-f-09f-10-반영-뒤-2026-12-01)).

onboarding 읽기 action 10개, 기준선 v4, 새 Foundation과 Policy Authoring Variable은 V-03에서 라이브 반영했다. 새 모델과 계정 통제의 평가 결과는 V-05에서 확인한다.

작업 상태의 기준은 [TASKS](TASKS.md)다.

## 합의와 미정 범위

- 브랜치·진행 관리 방식: [DEC-0028](DECISIONS.md#dec-0028).
- sandbox 운영: 단일 개인 AWS 계정, 공통 태그 `Owner`·`Project`·`Layer`([DEC-0030](DECISIONS.md#dec-0030)).
- 실행 방식: Parent Orchestrator와 Worker 모두 그래프 엔진 없는 일반 Python([DEC-0029](DECISIONS.md#dec-0029), [DEC-0035](DECISIONS.md#dec-0035)).
- 제품 범위·평가 의미는 [PRD](PRD.md), 구조는 [DESIGN](DESIGN.md), 결정은 [DECISIONS](DECISIONS.md)를 따른다.
- INITIAL에서 해석이 필요한 Terraform 좌표는 모델에 남긴다. 리터럴 판정 경계는 [ADR-0031](adr/ADR-0031-initial-assessment-static-terraform.md)을 따른다.
- 계정 단위 통제는 AWS 관점만 평가하며 GuardDuty·Inspector·KMS는 Worker 리전의 사실이다([ADR-0030](adr/ADR-0030-account-level-technical-controls.md)).

## 검증 상태

- 2026-11-23 로컬 기준선: ruff lint/format 통과, unittest unit 1595(skip 1)·contract 248·integration 23·security 119 모두 통과, frontend build 통과, gitleaks 전체 기록 오탐 4건(`.gitleaksignore`로 등록).
- 2026-12-01 sandbox에서 apply 완료 신호, GitHub 실행 검증, 자동 재평가를 확인했고 사용자가 라이브 E2E를 마쳤다. 2026-12-01 Bedrock 합성 Golden 27개 통과는 F-01 근거다.

상세 검증 결과는 날짜별 [worklog](worklogs/)를 연결한다.
