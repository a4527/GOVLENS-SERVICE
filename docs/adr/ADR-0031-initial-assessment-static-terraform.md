# ADR-0031 초기 평가에서 명시적 Terraform 값을 코드로 판정한다

- 결정일 2026-12-01
- 상태 Accepted (DEC-0037)
- 동의 근거는 사용자가 F-02에서 정적 값의 코드 판정, 동적 식의 모델 평가, Lambda 패키지의 버전 고정 HCL 파서 추가를 승인한 것이다.

## 배경

AWS Actual은 Catalog가 선언한 경로의 값으로 기술 통제를 판정한다. INITIAL IaC는 원문을 모델에 보내므로 명시적 Boolean이나 보존 일수도 모델 호출을 거친다. 같은 사실을 두 관점에서 서로 다른 방식으로 판단하면 불일치가 수동 검토로 남는다.

## 결정

승인된 commit의 HCL을 파싱한다. 승인된 AWS 리소스와 연결을 확정하고 Catalog가 요구하는 속성이 모두 명시적 리터럴이면 기존 술어를 적용한다. 판정 결과에 `decided_by: CODE`와 해당 블록의 근거 위치를 남긴다. 표현식·누락·모호성은 기존 모델 평가 경로로 보낸다. 적용 범위와 설정은 [DESIGN](../DESIGN.md#state-and-execution)과 [RUNBOOK](../RUNBOOK.md)에서 관리한다.

`python-hcl2`와 전이 의존성을 버전 고정하고 Foundation Lambda ZIP에 포함한다. 이 방식은 Terraform 실행 및 provider 접근 없이 파싱할 수 있다. Terraform plan은 provider가 계산한 값까지 제공하지만, INITIAL이 plan 생성과 추가 AWS 권한에 의존하게 된다. 모델 평가만 유지하는 방식은 설정은 간단하나 확정된 사실에도 추론 비용이 발생한다.

변수 평가·provider 기본값·모듈을 지원하려면 리소스 연결과 속성 근거의 경계를 다시 검토한다. Deployment Readiness의 plan 술어와 Post-Deploy Verification 평가 경로는 기존 계약을 따른다.

## 대체 관계

- [ADR-0023](ADR-0023-policy-to-rule-authoring.md) §2–3의 INITIAL IaC attribute-level 판정 범위를 확장한다. Terraform hint는 설명용으로 유지한다.
- [ADR-0024](ADR-0024-scoring-boundary-by-meaning.md) §E의 HCL 판단을 INITIAL에서 확정할 수 있는 리터럴에 한해 대체한다. 점수와 DRIFT 출처 규칙은 그대로 적용한다.
