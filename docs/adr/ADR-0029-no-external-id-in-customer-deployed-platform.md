# ADR-0029 · DEC-0034 · 고객 계정 배포형에서는 read Role에 External ID를 두지 않는다

- 결정일: 2026-11-30
- 상태: Accepted
- 동의 근거: 2026-11-30 대화에서 사용자가 "고객 계정에 어차피 둘 다 배포할 건데 external id가 필요없어진 거 아니야?"라고 묻고, 위험 분석을 들은 뒤 "현재 브랜치에서 external id 제거 같이 해, 관련 문서랑 이미지도 업데이트해 줘"라고 진행을 지시했다.
- 배경·이유: [ADR-0028](ADR-0028-github-app-scope-and-external-id-ownership.md) §4는 "AWS 권장 형태대로 External ID는 제3자(플랫폼)가 정해 상대에게 준다"는 전제로 플랫폼이 workload 저장소마다 External ID를 만들어 보관하게 했다. External ID가 막는 것은 한 서비스 회사가 여러 고객 계정에 Role로 들어갈 때 고객 A가 고객 B의 Role ARN을 넣어 서비스가 B에 접근하게 만드는 confused deputy다. Govlens는 그 구조가 아니다.
  1. 고객사가 자기 AWS 계정에 플랫폼을 설치한다(PRD). 플랫폼 계정 A와 workload 계정 B를 나눠도 둘 다 같은 고객사 소유이고, 여러 고객을 대신하는 제3자가 없다.
  2. Worker가 assume하는 Role ARN은 고객사 플랫폼 관리자가 보호된 배포 설정(`ASSESSMENT_READ_ROLE_ARNS`, 대상 JSON)에 넣은 값뿐이다. API 호출자는 Role ARN을 넘길 수 없고, Worker Role의 IAM 권한도 그 ARN만 assume하게 고정된다.
  3. read Role trust는 계정 전체가 아니라 Worker Role ARN 하나만 믿는다.
  4. Worker Role이 탈취되면 External ID Secret도 같이 읽히므로 추가 방어가 되지 않는다.
  반면 비용은 저장소마다 Secret 하나, onboarding의 유일한 계정 간 비밀값 전달, 스택 NoEcho 파라미터, bootstrap 스크립트의 생성·복원 로직, Secret ARN 집합 분리 검증이었다.
- 결정: customer-read Role trust는 `PlatformWorkerRoleArn` 하나만 허용하고 조건을 두지 않는다. Worker는 `ExternalId` 없이 AssumeRole한다. 평가·배포 대상 JSON에서 `aws_external_id_secret_id`를 없애고, 남아 있는 설정은 fail-closed로 거부한다(필드 집합 정확 일치). `ASSESSMENT_SECRET_ARNS`는 App 자격 Secret ARN만 담는다. onboarding 스택의 `ReadRoleExternalId` 파라미터와 sandbox 스크립트의 External ID Secret 생성을 없앤다.
- 대안·영향:
  - 유지(ADR-0028 §4): 막는 위험이 없는 상태에서 onboarding 단계와 비밀값 전달을 계속 요구한다.
  - 영향: 기존 onboarding 스택은 갱신 시 read Role trust의 조건만 빠진다(교체 없음). 배포 설정 Secret 두 개(`ASSESSMENT_*`, `DEPLOYMENT_RUNTIME_JSON`)를 새 형태로 바꾸고 foundation을 재배포해야 한다. 순서를 어기면 옛 설정은 Worker가 거부하고, 조건이 남은 trust는 External ID 없는 AssumeRole을 거부한다 — 둘 다 fail-closed다. 플랫폼 계정의 External ID Secret은 지운다.
- 미확정: 없음.
- 검증·재검토: Govlens를 여러 고객이 한 플랫폼을 함께 쓰는 SaaS로 바꾸거나, 호출자가 read Role ARN을 고를 수 있게 하면 confused deputy가 다시 가능해지므로 External ID를 되살린다.
- 대체 관계: DEC-0032(ADR-0028)의 결정 4(External ID 소유)를 대체한다. 결정 1–3(App 권한, 용도별 token, token 발급 위치)은 유효하다.
- 외부 근거: AWS IAM 사용자 가이드 "Access to AWS accounts owned by third parties"(External ID는 제3자가 여러 고객 계정에 접근할 때 confused deputy를 막는 용도). 관찰: 문서가 제3자 접근 상황을 전제한다.
