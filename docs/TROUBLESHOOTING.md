# Govlens 트러블슈팅

## 기록 기준

다음에 같은 문제를 더 빨리 해결하는 데 도움이 되는 사례를 남긴다. 아래 중 하나라도 해당하면 기록한다.

| 대상 | 판단 기준 |
| --- | --- |
| 원인 규명에 시간이 든 문제 | 여러 가설을 확인하거나 코드·로그·환경을 추적한 경우 |
| 재발 가능한 문제 | 재시작·배포·환경 변경·동시 요청 등에서 다시 발생할 수 있는 경우 |
| 설계·운영을 바꾼 문제 | 저장 구조·설정·권한·배포·복구 절차를 수정하게 된 경우 |
| 영향이 큰 문제 | 데이터 유실·잘못된 삭제·접근 권한·서비스 중단과 관련된 경우. 금방 해결해도 기록 |

단순 오타, 바로 해결된 문법 오류, 반복 가치 없는 일회성 실패는 제외한다. 같은 문제의 재발은 기존 사례에 발생일·달라진 조건·결과를 보충한다. 시간만으로 기계적으로 선별하지 않는다.

## 작성 방법

- 사례는 이 문서에 날짜와 제목을 붙여 간략히 기록한다. 날짜별 worklog에는 사례 링크와 그날의 작업 결과만 남긴다.
- 원인을 찾는 데 사용한 주요 가설·확인 근거를 포함하되 모든 시도와 로그를 나열하지 않는다. 확인된 사실·추정·미확인을 구분하며 미해결이면 원인 미확인과 다음 확인 항목을 적는다.
- 발생 환경을 로컬 개발·시험 중 의도적 장애·실제 운영으로 구분한다. 검증 조건과 한계를 남기고 비밀값·이메일·대화 원문은 복사하지 않는다.
- 설계나 결정이 바뀌면 해당 기준 문서를 갱신하고 사례에서는 링크로 연결한다.

최소 양식:

```markdown
### YYYY-MM-DD · 문제 제목

- 증상·발생 조건: 환경과 관찰한 현상.
- 원인과 근거: 주요 가설을 확인하거나 배제한 증거. 추정이면 명시.
- 해결: 적용한 수정 또는 임시 조치.
- 재검증: 확인 방법·결과·한계.
- 재발 방지·남은 과제: 예방 조치와 미해결 사항.
```

## 사례

### 2026-11-30 · Foundation 배포가 OIDC AssumeRole에서 거부됨

- 증상·발생 조건: 개인 sandbox(V-03). `Deploy Platform Foundation`의 `prepare-artifact` job이 `Could not assume role with OIDC: Not authorized to perform sts:AssumeRoleWithWebIdentity`로 12회 재시도 후 실패했다.
- 원인과 근거: deploy Role trust는 `repo:a4527/GOVLENS-SERVICE:environment:platform-*`만 허용했다. `gh api repos/a4527/GOVLENS-SERVICE/actions/oidc/customization/sub`를 확인하니 저장소가 immutable subject(`use_immutable_subject: true`)를 써서 토큰 `sub`가 `repo:<owner>@<owner-id>/<repo>@<repo-id>:environment:…` 형식이었다. `scripts/sandbox-bootstrap.sh`가 prefix를 저장소 이름으로 조립했고, `platform-deploy` Variable `OIDC_SUBJECT_PREFIX`도 같은 이름 기반 값이었다. OIDC provider·audience·Environment 이름은 일치했다. GOVLENS-CUSTOMER도 immutable subject라 customer 단계에서 같은 실패가 예정돼 있었다.
- 해결: 스크립트가 `gh api …/oidc/customization/sub`의 `sub_claim_prefix`를 읽어 두 저장소의 trust에 쓴다(사용자 정의 claim 템플릿이면 중단). 배포된 `*-bootstrap` 스택은 이전 템플릿 그대로 `GitHubOidcSubjectPrefix` 파라미터만 바꾼 change set(deploy Role trust 수정, 교체 없음)으로 갱신했고, `OIDC_SUBJECT_PREFIX` Variable을 immutable prefix로 바꿨다.
- 재검증: 실패한 job 재실행. 결과는 [2026-11-30 worklog](worklogs/2026-11-30.md).
- 재발 방지·남은 과제: OIDC trust prefix는 이름으로 조립하지 않고 GitHub가 실제 발급하는 값을 읽는다. bootstrap 스크립트가 `OIDC_SUBJECT_PREFIX` Variable도 같은 값으로 쓰고, Foundation deploy job은 AWS 자격 증명 전에 Variable과 자기 토큰의 `sub`를 대조해 다르면 올바른 값을 출력하고 멈춘다([PLATFORM_DEPLOYMENT](sandbox/PLATFORM_DEPLOYMENT.md)).
