# ADR-0030 · DEC-0036 · ISMS-P의 기술 통제 MANUAL 항목은 Catalog 확장으로 자동 판정한다

- 결정일: 2026-12-01
- 상태: Accepted
- 동의 근거: 2026-12-01 F-09 논의에서 사용자가 후보 셋 중 "기술 통제 자동화만"을 골랐다. 함께 고른 것은 다음과 같다.
  - 계정 단위 통제 포함
  - 기준값: RDS 백업 7일, 비밀번호 8자 이상에 대·소문자·숫자·특수문자를 모두 요구
  - Aurora의 다중 AZ는 미판정
  - 사람 판정을 기록하는 기능을 나중에 만들면 점수와 섞지 않고 별도 축으로 표시한다

## 배경·이유

ISMS-P 기준선(ADR-0026)으로 평가하면 116개 Rule 중 101개가 MANUAL이라 결과 대부분이 사람 검토 대기로 남았다(2026-11-30 라이브 평가). 그 가운데 15개는 조직 통제가 아니라 `TECHNICAL_CONTROL_NOT_YET_SUPPORTED`였다. 사람에게 넘어간 이유가 "판단이 필요해서"가 아니라 "Catalog가 근거를 아직 못 읽어서"였다는 뜻이다(ADR-0026 §7).

후보는 셋이었다.

- (A) 증적 제출·검토 기록 흐름
- (B) Catalog 확장으로 기술 통제를 자동 판정
- (A+B)

사용자는 B를 골랐다. 조직 통제 96개는 여전히 사람이 판정할 일이다. 그러나 기술 통제를 사람 검토로 남겨 둘 이유는 없고, 사실은 코드가 판정한다는 불변식(ADR-0024)에도 가장 잘 맞는다.

## 결정

1. **Catalog 통제 9개와 숫자 술어.** Catalog `2026-12-01`에 통제 9개를 추가하고, 술어 어휘에 `AT_LEAST`·`AT_MOST`를 추가한다.
   - RDS: 다중 AZ(2.12.1), 백업 보존 7일 이상(2.9.3·2.12.1)
   - 계정: root MFA(2.5.3·2.5.5), root 액세스 키 없음(2.5.5), 비밀번호 정책(2.5.4), 검증되는 다중 리전 CloudTrail(2.9.4·2.9.5·2.11.3), GuardDuty(2.10.9·2.11.3), Inspector(2.11.2), 고객 관리 KMS 키 자동 교체(2.7.2)
   - 결과적으로 `NOT_YET_SUPPORTED` 항목은 15개에서 5개로 준다. 남는 것은 2.5.1, 2.5.2, 2.5.6, 2.10.1, 2.10.8이다.
   - 자동 근거가 있는 항목도 MANUAL Rule은 그대로 둔다(ADR-0026 §5).
   - Registry는 r3, Profile은 v4가 된다.
2. **계정은 좌표 하나다.**
   - 리소스 유형 `AWS::Account::SecurityPosture`를 두고, `resource_id`는 AWS 계정 ID로 한다.
   - 이 좌표는 배포 설정에 적지 않는다. 모든 평가 대상이 자기 `aws_account_id`에서 만들고, 설정에 적으면 거부한다.
   - 이유: 리소스 목록에 의존하면 trail이 하나도 없는 계정이 "평가할 것 없음"으로 보인다.
   - adapter는 부재를 값으로 투영한다(trail 0개, 정책 없음은 false/0). 그래서 아무것도 켜지 않은 계정은 근거 부족이 아니라 FAIL이 된다.
3. **계정 통제는 AWS 관점만 평가한다.** 평가 유형은 `AWS`이고 IAC·DRIFT·배포 준비 phase가 없다. 계정 설정의 IaC는 평가 대상 Repository가 아닌 곳에 있는 것이 보통이다. RDS 통제 둘은 기존과 같이 HYBRID다.
4. **고객 read Role에 읽기 action 10개를 추가한다.**
   - `iam:GetAccountSummary`, `iam:GetAccountPasswordPolicy`
   - `cloudtrail:DescribeTrails`, `cloudtrail:GetTrailStatus`
   - `guardduty:ListDetectors`, `guardduty:GetDetector`
   - `inspector2:BatchGetAccountStatus`
   - `kms:ListKeys`, `kms:DescribeKey`, `kms:GetKeyRotationStatus`

   모두 읽기이며 키 material·정책 본문·사용자 이름은 싣지 않는다. 권한 거부는 그 서비스 절만 비우므로 해당 Rule만 `INSUFFICIENT_EVIDENCE`가 된다. 상태를 읽지 못한 trail·키가 있으면 0으로 쓰지 않고 그 절을 비운다.
5. **조치 허용 범위.** 새 통제 9개는 물려받을 legacy 판단이 없어 `MANUAL_ONLY`로 명시한다(생성 스크립트의 `BASELINE_ONLY_ELIGIBILITY`). ADR-0026 §6의 "물려받을 판단이 없으면 생성 실패"는 이 명시 목록에 대해서만 예외다.
   - 계정 설정은 이 Repository의 IaC가 바꿀 대상이 아니다.
   - 다중 AZ·백업 보존 변경은 재시작·비용이 따른다.

## 대안·영향

- **A(증적 제출·검토 기록).** 조직 통제 96개에 답이 생기지만 API·DB·콘솔·보관 정책이 새로 필요하다. 이번에는 채택하지 않았다.
- **계정 단위 통제 없이 RDS 두 개만.** 권한 변경은 없다. 그러나 15개 중 2개만 옮겨진다.
- **영향.**
  - 2026-12-01 이전에 만든 onboarding 스택의 고객은 스택을 갱신해야 계정 Rule이 판정된다. 갱신하지 않으면 해당 Rule이 근거 부족으로 남는다.
  - 평가마다 계정 읽기 호출이 일어난다. KMS는 키마다 2회다.
  - 기준선 v4를 게시하면 새 평가부터 계정 좌표가 생긴다.
  - 기존 평가의 판본(v3)은 그대로다.

## 검증·재검토

- GuardDuty·Inspector·KMS는 리전 단위다. 다른 adapter와 같이 Worker 기본 리전의 사실만 본다. 고객 workload가 여러 리전에 걸치면 이 판정은 부분적이다.
- Organization trail처럼 다른 계정에 홈이 있는 trail은 상태 조회가 거부될 수 있다. 그 경우 충족 trail을 하나도 찾지 못하면 근거 부족이 된다.
- 라이브 계정에서는 아직 확인하지 않았다. 다음 foundation 재배포·onboarding 스택 갱신 뒤 확인한다.
- 기준값(7일·8자)은 사용자 결정이다. 고객별로 달라야 하면 Rule 수준의 매개변수가 필요하다. 지금 Catalog 술어는 고정값이다.

## 대체 관계

- DEC-0026(ADR-0026) §6·§7을 보완한다. 대체하지는 않는다.
- 기준선의 자동 판정 범위와 `NOT_YET_SUPPORTED` 목록은 이 결정으로 바뀐다.
