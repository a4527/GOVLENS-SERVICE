# Govlens 진행 현황

마지막 갱신: 2026-12-01 · D-06, 기술 통제 자동 판정(F-09), 평가 규칙 점검(F-10), 모델 재측정·배정(F-08)

현재 단계: MVP 폐루프(평가 → Finding → 조치 PR → plan → 사람 승인 → apply → 재평가)의 코드는 모두 들어가 있고 fixture·단위·통합 테스트로 검증된다. 실제 sandbox에서는 Initial Assessment와 조치 patch 생성까지 완주했고(2026-09-03), 승인 뒤 apply dispatch의 422 원인을 고친 상태(2026-09-07)에서 팀 작업이 멈췄다. 라이브 apply·Post-Deploy Verification은 아직 확인되지 않았다.

## 현재 작업 상태

| 작업 | 상태 | 확인된 범위와 다음 단계 |
| --- | --- | --- |
| 개인 프로젝트 전환 (D-01, V-01) | DONE | `main` + 작업 브랜치 PR로 CI 규칙 변경, 문서 구조 재편, 기준선 테스트 통과. [worklog](worklogs/2026-11-23.md) |
| 배포 이름 정리 (D-03) | IN PROGRESS | 1단계(운영 이름) 반영, 2단계(내부 코드·fixture·테스트 이름) 남음([DEC-0031](DECISIONS.md#dec-0031)). [worklog](worklogs/2026-11-27.md) |
| 운영 계정 결정 (V-02) | DONE | 팀 sandbox 계정은 접근 불가, 개인 계정 하나에 플랫폼·고객을 함께 두고 Foundation은 유지·workload는 매일 삭제([DEC-0030](DECISIONS.md#dec-0030)) |
| 개인 계정 sandbox 구성 (V-10, V-11, V-03, V-12) | IN PROGRESS | bootstrap → foundation(`fixture`) → customer onboarding 배포 완료(V-11 DONE), GitHub Environment 4개 구성, 고객 terraform-plan smoke 성공, GitHub App 등록 후 foundation `live` 재배포(평가 범위는 S3 sandbox 버킷 하나). 다음은 정책 카탈로그·Cognito 사용자(RUNBOOK §8) → workload teardown 절차(V-12). [worklog](worklogs/2026-11-30.md) |
| 폐루프 라이브 E2E (V-04, V-05) | IN PROGRESS | read Role 권한 확인(V-04 DONE). `live` 배포 완료. 다음은 안전한 S3 기준선 apply와 평가 E2E(RUNBOOK §9) |
| 품질 근거 확장 (F-01, V-06, V-07) | TODO | EC2/RDS/ALB Golden Case, 점수 경계 라이브 측정, M4 release gate 실측 |
| 관측 구현 (O-01–O-05) | TODO | 현재는 Artifact CloudTrail과 정책 추출 DLQ 알람 1개뿐. 구조화 로그·핵심 알람부터 |

사용자 지정 순서의 D-06 → F-08 → F-09 → F-10은 2026-12-01에 코드·문서로 마쳤다.

- ISMS-P 기준선은 r3/v4가 됐다. 자동 판정 항목은 21개이고 "지원 예정"은 5개다([ADR-0030](adr/ADR-0030-account-level-technical-controls.md)).
- 버킷 정책 두 Rule은 코드가 판정한다.
- 모델 배정: Assessment·Parent·Policy Authoring = Claude Haiku 5.5, Remediation = Claude Sonnet 5.5([측정 기록 §7](evaluations/data/model-reselection-20261201.md#7-재측정과-배정-f-09f-10-반영-뒤-2026-12-01)).

라이브 반영은 V-05 E2E에서 함께 확인한다.

- onboarding 스택 갱신(읽기 action 10개)
- 기준선 v4 게시
- foundation 재배포(IAM 모델 ARN, `POLICY_AUTHORING_MODEL_PROFILE_JSON`)

작업 상태의 기준은 [TASKS](TASKS.md)다.

## 합의와 미정 범위

- 브랜치·진행 관리 방식: [DEC-0028](DECISIONS.md#dec-0028).
- sandbox 운영: 단일 개인 AWS 계정, 공통 태그 `Owner`·`Project`·`Layer`([DEC-0030](DECISIONS.md#dec-0030)).
- 실행 방식: Parent Orchestrator와 Worker 모두 그래프 엔진 없는 일반 Python([DEC-0029](DECISIONS.md#dec-0029), [DEC-0035](DECISIONS.md#dec-0035)).
- 제품 범위·평가 의미는 [PRD](PRD.md), 구조는 [DESIGN](DESIGN.md), 결정은 [DECISIONS](DECISIONS.md)를 따른다.
- IaC 관점 INITIAL 판정은 HCL parser 계층이 생길 때까지 모델이 판단한다(F-02).
- 계정 단위 통제는 AWS 관점만 평가하며 GuardDuty·Inspector·KMS는 Worker 리전의 사실이다([ADR-0030](adr/ADR-0030-account-level-technical-controls.md)).

## 검증 상태

- 2026-11-23 로컬 기준선: ruff lint/format 통과, unittest unit 1595(skip 1)·contract 248·integration 23·security 119 모두 통과, frontend build 통과, gitleaks 전체 기록 오탐 4건(`.gitleaksignore`로 등록).
- 라이브(AWS/GitHub/Bedrock) 검증은 2026-09-07 이후 실행하지 않았다.

상세 검증 결과는 날짜별 [worklog](worklogs/)를 연결한다.
