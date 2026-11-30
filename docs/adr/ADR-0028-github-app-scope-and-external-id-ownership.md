# ADR-0028 · DEC-0032 · GitHub App 권한·token 발급과 External ID 소유

- 결정일: 2026-11-30
- 상태: Partially Superseded — 결정 4(External ID 소유)는 [ADR-0029](ADR-0029-no-external-id-in-customer-deployed-platform.md)(DEC-0034, 2026-11-30)가 대체
- 동의 근거: 2026-11-30 대화에서 사용자가 세 항목을 추천안대로 진행하기로 했다("1,2,3번 다 추천대로 진행할게"). token 갱신은 이미 구현된 Worker 발급 방식을 확인한 뒤 "기존 방식 유지"를 선택했다.
- 배경·이유: 고객 onboarding 런북을 다시 쓰면서 문서와 코드의 어긋남 세 가지가 드러났다.
  1. ADR-0019 §6은 App 권한을 `contents`·`pull_requests` write로만 정했지만, Deployment Worker는 같은 token으로 `actions/workflows/…/dispatches`를 호출하고 `actions/runs/…`·`…/artifacts`를 읽는다. GitHub는 이 호출을 Actions 권한으로 허가한다.
  2. PLATFORM_DEPLOYMENT는 "Worker는 installation token만 받고 App private key는 받지 않는다"고 적었지만, 코드(`agent/runtime/github_app_token.py`, 2026-09 `f5b92fa`)는 App 자격 JSON을 받아 Worker가 1시간 token을 직접 발급한다. 사람이 token을 넣다가 라이브에서 만료로 멈춘 뒤 바꾼 것이다. 다만 발급한 token은 설치 범위 전체 권한을 가졌다.
  3. onboarding 스택이 External ID Secret을 workload 계정에 만들었다. Govlens는 고객 계정에 설치하는 제품이며(PRD) 고객은 플랫폼과 workload를 다른 계정에 둘 수 있는데, 그 경우 플랫폼 Worker가 Secret을 읽을 수 없다.
- 결정:
  1. **App 권한.** App은 Contents write, Pull requests write, Actions write(Metadata read는 GitHub 기본)를 갖고 Workflows 권한은 갖지 않는다. Actions write는 이미 있는 workflow를 실행·조회하는 권한이며 workflow 파일을 바꾸지 못하므로 ADR-0019 §6의 경계(App이 workflow를 쓸 수 없다)는 유지된다. apply는 여전히 Govlens 승인, Environment reviewers, 저장된 plan·`plan_hash`·state 재검증을 통과해야 한다.
  2. **용도별 token.** Worker는 발급할 때마다 대상 저장소 하나와 용도의 권한만 요청한다: 읽기(평가·IaC 읽기·commit 확인) `contents: read`, 조치 PR `contents: write`·`pull_requests: write`, 배포 `contents: read`·`actions: write`. App에 없는 권한을 요청하면 GitHub가 거절하므로 fail-closed다.
  3. **token 발급 위치.** App 자격 JSON(`app_id`, `installation_id`, `private_key`)은 Secrets Manager에 두고 Worker가 필요할 때 발급한다(기존 구현 유지). 별도 갱신 Lambda는 만들지 않는다.
  4. **External ID 소유.** 플랫폼이 고객 대상(workload 저장소)마다 External ID를 만들어 플랫폼 계정 Secrets Manager에 둔다. onboarding 스택은 그 값을 NoEcho 파라미터로 받아 read Role trust에만 넣고 Secret을 만들지 않는다. 계정이 나뉘면 플랫폼 관리자가 값을 보호된 경로로 workload 계정 관리자에게 전달한다.
- 대안·영향:
  - token 갱신 Lambda(key는 갱신 Lambda만 읽고 Worker는 token만 읽음): key 노출 범위가 가장 좁지만 Lambda·스케줄·IAM·알람을 더하고 이미 라이브에서 동작한 발급 경로를 바꾼다. 용도별 token만으로 발급된 token의 권한은 같은 수준으로 좁아지므로 채택하지 않았다.
  - App 권한을 그대로 두고 dispatch를 다른 자격으로: Deployment가 별도 PAT나 두 번째 App을 쓰게 되어 자격이 늘고, PAT는 사람 계정에 묶인다.
  - External ID Secret을 workload 계정에 두고 리소스 정책·고객 관리 KMS 키로 공유: 고객 쪽 설정이 늘고 키 정책 변경 하나로 연결이 끊긴다. AWS의 권장 형태도 제3자(여기서는 플랫폼)가 External ID를 정해 상대에게 주는 것이다.
  - 영향: 기존 sandbox onboarding 스택은 갱신 시 workload 계정 Secret이 삭제되고 trust의 External ID가 플랫폼 값으로 바뀐다. App 설치 전이므로 사용 중인 연결은 없다.
- 미확정: private key를 KMS에 반입해 `kms:Sign`으로 서명하는 강화(모듈 docstring의 후속 과제). App 자격 Secret을 읽는 Worker 범위를 더 줄이는 것.
- 검증·재검토: 용도별 token은 단위 테스트로 요청 본문을 고정했다. 실제 GitHub에서 세 용도가 모두 허가되는지는 App 생성 후 V-05에서 확인한다. GitHub가 Actions 권한 이름이나 access_tokens 범위 지정 방식을 바꾸면 재검토한다.
- 대체 관계: DEC-0019(ADR-0019) §6의 App 권한 목록을 대체한다. §6의 나머지(workflow는 고객이 수동 설치, Workflows 권한 금지, Environment reviewers 2차 게이트)는 유효하다.
- 외부 근거: GitHub REST "Create an installation access token for an app"(`repositories`·`permissions`로 범위 축소), "Create a workflow dispatch event"(App은 Actions write 필요). AWS IAM "Access to AWS accounts owned by third parties"(External ID는 제3자가 정해 고객에게 준다). 모두 문서 기준이며 이 저장소에서 라이브로 확인한 것은 아니다.
