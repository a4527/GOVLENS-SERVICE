# 점수 경계 라이브 회귀 측정 — 2026-12-02 (V-06)

[score-boundary-20260905.md](score-boundary-20260905.md) §3 절차를 실제 Bedrock으로 실행했다.

- 명령: `python scripts/measure_score_consistency.py --repetitions 5` (개인 sandbox 계정 자격 증명)
- Model Profile: `assessment-claude-haiku-5-5-v1` (`us.anthropic.claude-haiku-5-5`), prompt `assessment-three-perspective-rubric-v3`, rubric `m1-three-perspective-v1`
- Case 24 × 5회, Bedrock 호출 50회(모델 판정 Case 10 × 5). 계약 오류 0, 과대평가 후보 0

## 결과

| 판정 주체 | Case | 실행 | 기대 status 정확도 | 반복 일치 |
| --- | --- | --- | --- | --- |
| CODE | 14 | 70 | **1.0** | 1.0 |
| MODEL | 10 | 50 | **0.9** (9/10 Case) | **1.0** |

- CODE 1.0: 술어·문서 모양이 맞다(§3의 첫 조건 충족).
- MODEL: 2026-09-05 값(정확도 21/24, 일치 8/9)보다 좋다. 모든 Case가 5회 같은 status를 냈다.
- 기대 전이 9개 모두 방향이 맞고, 정책 문구 불변·속성 순서 불변도 통과했다.

## 틀린 Case: `ec2-private-actual` (기대 PASS → 5/5 `INSUFFICIENT_EVIDENCE`)

입력은 private 서브넷(`MapPublicIpOnLaunch=false`)의 EC2이고, 공인 IP가 없으므로 `PublicIpAddress`·ENI `Association` 필드가 **없다**(실제 `DescribeInstances` 응답과 같은 모양). 모델은 "필드가 없으니 공인 IP가 없는지 확인할 수 없다"며 판정을 보류했다(진단 실행 2회 rationale 동일 취지). 위반 쪽(`ec2-public-ip-actual`)은 5/5 FAIL로 맞혔다.

즉 오류는 한 방향(준수를 미판정으로)이고 거짓 PASS는 없다. 원인은 "필드 없음 = 공인 IP 없음"이라는 AWS 응답 관례가 모델 입력에 드러나지 않는 것이다. 
## 조치와 재측정

사용자 결정(2026-12-02): 공인 IP가 없다는 사실을 코드가 적어서 넘긴다. EC2 읽기 어댑터(`agent/runtime/assume_role_ec2_resource_tool.py`)가 인스턴스와 모든 ENI의 공인 IPv4를 모아 `attributes.public_ipv4_addresses`(정렬·중복 제거, 없으면 빈 목록)를 만든다. 측정 fixture도 같은 field를 싣는다. Rule·술어·prompt는 바꾸지 않았다 — "private tier인가"는 여전히 모델 해석이다.

EC2 4 Case × 5회 재측정(Bedrock 20회): `ec2-private-actual` 5/5 PASS(100), `ec2-public-ip-actual` 5/5 FAIL, IAC 두 Case 그대로. 계약 오류 0. 모델 rationale이 빈 목록을 근거로 든다. 이를 반영하면 MODEL 판정 정확도는 10/10이다.

원본 표: [score-boundary-20261202-live-raw.md](score-boundary-20261202-live-raw.md)(조치 전 24 Case 전체).
