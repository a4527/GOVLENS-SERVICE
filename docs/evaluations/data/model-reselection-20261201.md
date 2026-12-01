# 역할별 모델 재측정 (F-08) — 2026-12-01

`BEDROCK_MODEL_SELECTION.md`의 2026-08-31 측정은 `bench/`의 자체 prompt로 잰 것이라 런타임과 계약이
다르다. 이번에는 **런타임 어댑터와 현재 prompt를 그대로** 쓰고 Model Profile의 `model_id`만 바꿔
네 역할(Assessment·Parent·Remediation·Policy Authoring)을 다시 쟀다.

**모델 배정은 바꾸지 않았다.** 평가 규칙·지표가 F-09·F-10에서 바뀔 수 있어, 이 문서는 측정값과
해석만 남긴다(사용자 결정, 2026-12-01). 합격선을 정하지 않는다.

## 1. 조건

| 항목 | 값 |
| --- | --- |
| 계정·리전 | 개인 sandbox, `us-east-1` (Bedrock Converse) |
| 코드 | `feature/f08-model-reselection` (D-06 `838c39e` 위) |
| 입력 | 합성 Terraform 저장소(S3·RDS·EC2·ALB, 7개 파일)와 ISMS-P 기준선 `profile-isms-p-baseline@v3`. 고객 데이터 없음. Policy Authoring만 로컬 `policies-local/isms-p-2023-10-31.xlsx`(저장소 밖) |
| 도구 | `scripts/compare_{assessment,parent,remediation,authoring}_models.py` |
| 반복 | Assessment 33건×5, Parent 15건×5, Remediation 16건×3, Policy Authoring 표본 12 chunk×2 |
| 재시도 | Assessment·Parent는 없음(계약 위반 빈도가 관측치). Remediation·Policy Authoring은 런타임과 같음(빠진 블록 되묻기 1회, chunk 3회) |
| 저장 | 응답 원문·rationale·patch 본문·정책 원문은 남기지 않음 |

### compat 측정

Claude 5.x와 gpt-oss는 reasoning 모델이라 현재 어댑터로는 호출이 실패한다.

| 현상 | 원인 |
| --- | --- |
| `ValidationException: temperature is deprecated` | 어댑터가 `temperature: 0`을 보낸다 |
| `Bedrock response must contain one text block` | 응답에 `reasoningContent` 블록이 text 앞에 붙는다 |
| `Bedrock response is not JSON` (`stopReason=max_tokens`) | reasoning이 `maxTokens=1024`를 먼저 쓴다(Assessment·Parent) |

`--compat`은 세 가지를 바꿔 잰다: `temperature` 제거, `reasoningContent` 블록 무시, `maxTokens`
최소 4096. **표의 (compat) 모델을 쓰려면 어댑터에도 같은 변경이 필요하다.**

### 호출할 수 없는 모델

`us.anthropic.claude-sonnet-4-5-20250929-v1:0`(현재 Remediation Profile)과 Haiku 4.5는 이 계정에서
`ResourceNotFoundException: Model use case details have not been submitted for this account`로
실패했다. Claude 5.x는 같은 계정에서 호출된다. 이 상태로는 라이브 조치 patch 생성이 실패한다.

## 2. Assessment — IAC 관점, ISMS-P 자동 판정 Rule 15개

준수 저장소에서 15건(PASS), Rule마다 그 Rule만 어긴 변형 15건(FAIL), 버킷 정책을
`data "aws_iam_policy_document"`로 쓴 변형 3건(V-16 모양). AWS_ACTUAL은 ISMS-P Rule에서 전부 코드가
판정하므로 제외했다.

| 모델 | 정확도 | FN | FP | 계약 위반 | 반복 일치 | 기대 파일 인용 | p50 ms | 입력/출력 토큰 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `amazon.nova-lite-v1:0` (현재) | 0.32 | 38 | 0 | 65 | 0.84 | 0.40 | 1,112 | 3,443 / 115 |
| `amazon.nova-micro-v1:0` | 0.44 | 60 | 0 | 2 | 0.99 | 0.80 | 806 | 3,443 / 73 |
| `us.amazon.nova-2-lite-v1:0` | 0.72 | 41 | 0 | 0 | 0.99 | 0.95 | 1,235 | 2,786 / 115 |
| `qwen.qwen3-coder-next` | 0.88 | 13 | 2 | 5 | 0.98 | 0.96 | 1,546 | 2,852 / 121 |
| `openai.gpt-oss-120b-1:0` (compat) | 0.90 | 2 | 4 | 0 | 0.94 | 0.98 | 2,907 | 2,836 / 445 |
| `us.anthropic.claude-haiku-5-5` (compat) | **0.94** | 4 | 0 | 0 | 0.97 | 1.0 | 3,490 | 4,570 / 659 |

FN = 위반을 PASS로 본 실행(165회 중). 정확도의 나머지 오답은 `INSUFFICIENT_EVIDENCE`·`MANUAL_REVIEW`·
계약 위반이다.

- Nova Lite의 계약 위반은 라이브 V-16과 같은 모양이다: 근거에 capability key(`S3.PUBLIC_ACCESS_BLOCK`),
  `파일:리소스 주소`, 줄 범위(`bucket_policy.tf:10-26`)를 적거나 객체로 감싼다. 현재 모델이 위반을
  놓치는 빈도(FN 38)도 높다.
- Nova Micro·Nova 2 Lite는 계약은 지키지만 일부 플래그만 꺼진 위반, 로그·암호화 설정 부재를 PASS로 본다.
- Haiku 5.5의 FN 4는 모두 `ec2_sg_ingress_restricted-violation`(앱 보안 그룹의 SSH `0.0.0.0/0`)이다.
  같은 파일의 ALB 보안 그룹 443 `0.0.0.0/0`(정상)과 혼동한 것으로 보인다. 나머지 오답 6회는 보수
  판정(`INSUFFICIENT_EVIDENCE` 5, `MANUAL_REVIEW` 1)이다.

## 3. Parent — routing · selector · Policy Q&A 근거

한국어 위주 15건: intent 5종, 메시지에 있는 selector 추출(없는 값을 지어내지 않기), Q&A 문맥 안 Rule
인용(3건)과 문맥 밖 질문에서 Rule을 지어내지 않기(2건).

| 모델 | 완전 정답 | intent | selector | Q&A 인용 | 지어낸 Rule | 오류 | p50 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `amazon.nova-lite-v1:0` (현재) | 0.72 | 1.0 | 0.73 | 0.33 | 0 | 0 | 1,168 |
| `amazon.nova-micro-v1:0` | 0.45 | 0.80 | 0.40 | 0.27 | 0 | 5 | 860 |
| `us.amazon.nova-2-lite-v1:0` | 0.61 | 0.93 | 0.69 | 0.13 | 0 | 4 | 1,441 |
| `google.gemma-3-4b-it` | 0.40 | 0.60 | 1.0 | 0.0 | 0 | 30 | 1,058 |
| `zai.glm-4.7-flash` | 0.40 | 0.48 | 1.0 | 0.6 | 0 | 30 | 1,086 |
| `us.anthropic.claude-haiku-5-5` (compat) | **0.99** | 1.0 | 0.98 | 1.0 | 0 | 0 | 2,378 |

- Gemma 3 4B(2026-08-31 추천 후보)는 입력 토큰이 324로, 시스템 prompt와 정책 문맥이 전달되지 않는 것으로
  보인다. selector를 계약과 다른 모양으로 내 30회가 오류였다.
- **문맥 상한 문제(기존).** `OrchestrationService`는 Profile Rule 중 앞의 `_MAX_CONTEXT_RULES`=40개만
  문맥에 싣는다. ISMS-P Profile은 116개이고 자동 판정 Rule 15개는 101–115번째라, S3·RDS 같은 기술
  통제 질문의 근거가 문맥에 없다(2.6.2 이후 항목도 같다). 그래서 Q&A Case는 문맥 안 Rule(2.2.4·2.5.1·
  2.5.4)로 잡았다. 처리는 F-10에서 한다.

## 4. Remediation — 위반 → Terraform patch

Rule 하나만 어긴 변형 16건. patch를 코드로 확인했다: 그 Rule 술어 충족, 다른 Rule 술어 유지(회귀),
`terraform validate`(Terraform 1.17.2, AWS provider ~> 5.0).

| 모델 | 해결률 | 회귀 | validate 실패 | 되묻기 | 변경 줄 | p50 ms | 입력/출력 토큰 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `us.anthropic.claude-sonnet-4-5-20250929-v1:0` (현재) | 호출 불가 | | | | | | |
| `mistral.devstral-2-123b` | 0.96 | 0 | 2 | 0 | 4 | 5,801 | 2,829 / 349 |
| `us.amazon.nova-2-lite-v1:0` | 0.90 | 0 | 0 | 3 | 4 | 2,004 | 2,642 / 330 |
| `qwen.qwen3-coder-next` | 0.58 | 3 | 15 | 3 | 10 | 4,738 | 2,703 / 465 |
| `us.anthropic.claude-haiku-5-5` (compat) | **1.0** | 0 | 0 | 0 | 2 | 3,830 | 4,342 / 894 |
| `us.anthropic.claude-sonnet-5-5` (compat) | **1.0** | 0 | 0 | 0 | 4 | 3,157 | 4,342 / 560 |

## 5. Policy Authoring — 운영 추출기, ISMS-P 원문

334 unit, 67 chunk(`UNITS_PER_CHUNK=6`, overlap 1) 중 고르게 뽑은 12 chunk × 2회. 문서는 chunk가
하나라도 실패하면 실패하므로 문서 성공 추정 = chunk 성공률^67.

| 모델 | chunk 성공 | 문서 성공 추정 | 분류 합계 (AUTOMATABLE/MANUAL/UNSUPPORTED) | p50 ms | 입력/출력 토큰 |
| --- | ---: | ---: | --- | ---: | ---: |
| `amazon.nova-lite-v1:0` | 0.79 | 0.0 | 26 / 48 / 6 | 5,908 | 5,412 / 948 |
| `qwen.qwen3-next-80b-a3b` | 0.92 | 0.003 | 5 / 79 / 35 | 14,031 | 4,240 / 1,021 |
| `us.amazon.nova-2-lite-v1:0` | 1.0 | 1.0 | 0 / 56 / 28 | 3,880 | 4,218 / 784 |
| `zai.glm-4.7` | 1.0 | 1.0 | 3 / 129 / 4 | 9,452 | 4,315 / 882 |
| `us.anthropic.claude-haiku-5-5` (compat) | 1.0 | 1.0 | 1 / 137 / 2 | 10,162 | 8,363 / 2,730 |
| `us.anthropic.claude-sonnet-5-5` (compat) | 1.0 | 1.0 | 2 / 134 / 0 | 7,473 | 8,363 / 1,366 |

- Nova Lite의 문서 성공 추정 0은 2026-09-05 라이브에서 ISMS-P 추출이 완주하지 못한 기록
  ([authoring-isms-p-20260905](authoring-isms-p-20260905.md))과 맞는다.
- 성공한 모델끼리 분류 경향이 다르다(Nova 2 Lite는 1/3을 UNSUPPORTED, Claude는 거의 전부 MANUAL).
  **분류가 맞는지는 재지 않았다** — 정답 라벨이 없다. 이 표는 완주 가능성과 비용만 말한다.

## 6. 해석과 한계

- 네 역할 모두에서 `us.anthropic.claude-haiku-5-5`(compat)가 1위 또는 공동 1위였다. 단가는 Anthropic
  1차 API 기준 $0.10/$0.50 per 1M 토큰(Bedrock 가격은 별도 책정, 미확인)으로 Sonnet 5.5($2/$10)의
  1/20이다. 지연은 Nova 계열의 2–3배다.
- 채택하려면 네 어댑터의 compat 변경(§1), Profile JSON, IAM 모델 ARN(`platform-foundation.yaml`),
  `POLICY_AUTHORING_MODEL_PROFILE_JSON` Variable을 같은 변경에서 바꿔야 한다.
- 입력은 합성 저장소 하나와 짧은 메시지 15건이다. 실제 고객 저장소(파일 수·크기·모듈)와 실제 사용자
  질문에서의 성능은 재지 않았다. Remediation 술어는 이 fixture 모양에 맞춘 정규식이다.
- Case가 바뀌면 값도 바뀐다. F-09·F-10으로 Rule·판정 기준이 바뀐 뒤 같은 도구로 다시 재고 그때
  배정을 정한다.
