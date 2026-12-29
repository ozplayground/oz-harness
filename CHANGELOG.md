# Changelog

## [1.0.2] - 2026-12-29

저장소 점검에서 나온 두 가지를 고쳤다.

### Fixed

- `react-patterns`와 `frontend-a11y` 스킬이 이 하네스에 없는 규칙 파일·스킬·에이전트·명령을 가리키던 줄을 지웠다
- `frontend-developer`와 `ux-designer`가 쓰는 playwright 플러그인을 `.claude/settings.json`에 켰다. 설치하면 대상 프로젝트에도 켜진다. 전에는 사용자 설정에 이 플러그인이 없으면 두 에이전트에 브라우저 도구가 빠졌다

## [1.0.1] - 2026-12-29

설치한 프로젝트의 run에서 사용자가 바로잡은 규칙을 옮겼다.

### Added

- 문서 표준에 저장소 루트 `README.md`(`templates/repo-readme.md`)와 개발자 가이드 `docs/dev/guide.md`(`templates/dev-guide.md`)를 넣었다
- 보고서에 "반환한 리소스" 절. task에서 만든 컨테이너·볼륨·이미지·빌드 캐시·빌드 산출물·테스트 DB를 지운 명령과 결과를 적는다
- 테스트 이미지는 하나만 만들고 명령만 바꿔 쓴다. 뒤 task가 이어 쓰는 이미지와 전용 빌더(`docker buildx rm`)는 마지막으로 쓰는 task가 지운다
- DB 테스트는 로컬 실행 문서가 정한 길로만 돌리고, DB 역할을 만들거나 권한을 바꾸지 않는다
- 사용자가 "X를 제거"라고 했으면 X가 하던 일을 다른 기반으로 다시 만들어 남기지 않는다(`orchestration`)
- 배포 환경이 주어지지 않았으면 아키텍처 결정에 CI·릴리스 파이프라인을 넣지 않고 로컬 빌드 명령까지만 정한다(`architecture`)
- 무인 모드에서는 `AskUserQuestion`을 부르지 않고, 리더의 일이 멈출 때 `PushNotification`으로 알린다(`unattended`)
- 대상 프로젝트 규약에 "확인한 사실만 말하고, 확인하지 않았으면 모른다고 한다"

### Changed

- 리더는 빌드·테스트를 돌리지 않는다. 코드의 완료 판정은 에이전트 보고서에 적힌 실행 명령과 결과로 하고, 기준선 테스트는 워크트리를 받은 에이전트가, 머지 뒤 확인과 run 끝의 전체 테스트는 검증 task가 돌린다
- verifier는 진단에도 셸 `docker run`을 쓰지 않고, 테스트가 끝나면 자기가 만든 리소스를 지운다. devops는 테스트용 compose를 이미지 하나로 짠다

## [1.0.0] - 2026-12-09

하네스가 설치된 프로젝트에서 자기 실행 기록으로 스스로를 고치는 절차를 넣었다. 그리고 실제 run 기록(두 프로젝트, task 1,400여 개)을 분석해 드러난 하네스 결함을 고쳤다. 프로젝트 이름은 oz-harness로 바꿨다.

### Added

- **하네스 자가개선.** `harness-improvement` 스킬과 `harness-improver` 에이전트(`opus`, high). 실행 기록에서 신호를 뽑고, 신호가 가리키는 원본을 읽어 원인을 버그·모순·공백·비효율·미준수·도구 부족으로 가르고, 변경 하나가 항목 하나인 개선안을 낸다. 사용자가 고른 항목만 변경 하나에 커밋 하나로 적용하고, `.claude/HARNESS-CHANGES.md`에 근거와 잴 지표를 남긴 뒤 다음 run의 감사에서 효과를 본다. 버그와 모순은 한 번 나와도 고치고, 그 밖은 서로 다른 task에서 두 번 이상 나왔을 때만 규칙으로 만든다. 완료를 판정하는 장치를 느슨하게 하는 변경은 사용자가 그 항목을 짚어 승인해야 한다
- **도구 보강.** 지침으로 풀리지 않고 도구가 있어야 풀리는 문제면 자가개선 절차가 MCP 서버와 플러그인 후보를 조사해 평가하고(필요를 덮는가, 유지 주체, 권한과 hook, 컨텍스트 비용, 시크릿) 프로젝트의 `.claude/settings.json`, `.mcp.json`, 에이전트 정의에 적용하는 항목을 개선안에 넣는다
- **`harness-audit.py`.** `record`는 `SubagentStop` hook이 불러 서브에이전트 기록을 한 줄로 요약한다(토큰, 컨텍스트 크기, 도구 오류, 권한 거부, 반복 명령, 로드된 스킬). `run <run>`은 원장·리더 메모·실행 요약에서 신호를 뽑아 감사 보고를 쓴다. `lint`는 에이전트·스킬 정의를 검사한다(머리, 없는 스킬·파일 참조, 스크립트 문법, 크기). `trend`는 지난 감사의 지표를 run별로 나란히 보여 준다
- **설치 기록.** `install.sh`가 `.claude/harness.json`에 버전과 파일 해시를 적는다. 다시 설치할 때 그 프로젝트에서 고친 파일과 더한 파일은 그대로 두고, 양쪽이 다 고친 파일은 원본 것을 `.claude/harness-incoming/`에 둔다. `--overwrite`는 백업을 남기고 원본으로 바꾼다. 전에는 `.claude/agents`와 `.claude/skills`를 통째로 지우고 다시 복사해서 프로젝트에서 고친 내용이 사라졌다
- `install.sh`가 대상 프로젝트의 `.claude/settings.json`에 `SubagentStop` hook을 등록한다
- `ledger.py edit` — 등록한 task의 제목·경로·완료 기준·의존·에이전트를 고친다. `ledger.py cancel` — 하지 않기로 한 task를 `cancelled`로 닫는다. 전에는 고칠 방법이 없어 리더가 `tasks.json`을 손으로 고치거나 task를 `failed → done`으로 닫고 새 번호로 다시 등록했다
- `ledger.py set <id> pending` — 요구가 바뀌어 다시 계획할 task를 되돌린다. `set <id> running --agent-id` — 던진 서브에이전트의 id를 task에 적는다
- `agent-check.py`의 "컨텍스트 큼" 알림. 마지막 턴의 입력이 `--context-limit`(기본 400k)을 넘은 인스턴스를 알리고, 리더는 그 인스턴스에 다음 일을 얹지 않고 새 인스턴스에 던진다
- run 공통 브리프 `_tasks/<run>/common-brief.md`. 모든 task에 해당하는 환경 사실(설치·테스트 명령, 도구 경로, 포트, 금지 명령)을 한 번 쓰고 브리프에서 경로로 준다. 전에는 리더가 같은 줄을 브리프마다 덧붙였다
- notes의 종류 `하네스`. 지침대로 해서 실패한 것, 규칙이 없어 그 자리에서 정한 것, 우회한 것을 리더가 적어 두면 감사가 모은다
- `VERSION` 파일

### Changed

- 프로젝트와 저장소 이름을 oz-harness로. `CLAUDE.md`의 하네스 절 표시도 `<!-- oz-harness begin/end -->`이고, 옛 표시가 있는 프로젝트는 설치 때 새 표시로 바뀐다
- 승인 전(`planning`)에 `security`와 `spec-writer` task도 `ready`가 된다. 보안 요건과 PRD는 아키텍처보다 먼저 나와야 하는데 원장이 막아서 리더가 승인을 앞당겨 불렀다
- 기준선 테스트는 run 브랜치의 커밋마다 한 번. 워크트리를 만들 때마다 돌리지 않는다. 대신 task를 머지한 뒤 run 브랜치에서 빌드·타입 검사와 바뀐 모듈의 테스트를 돌린다
- 머지한 task의 워크트리는 붙을 판정과 재작업이 없으면 바로 지운다. 전에는 run이 끝날 때까지 전부 남아 빌드 산출물이 디스크를 채웠다
- 스킬이 실제로 로드됐는지는 리더가 기록을 직접 여는 대신 `harness-audit.py run`의 "정의의 스킬이 로드되지 않은 호출"로 본다

### Fixed

- 경로 겹침 검사의 거짓 양성. 닫힌 task와의 겹침을 오류로 봤고, 접두 비교 때문에 `src/Form.tsx`와 `src/FormShell.tsx`, 문자 범위가 다른 두 glob을 겹친다고 봤다
- 재작업 task의 `done`과 2차 판정이 서로를 기다렸다. 재작업을 닫으려면 지적이 해소돼 있어야 하는데 해소를 확인하는 2차 판정은 재작업이 닫혀야 시작됐다. 같은 대상의 2차 판정 task가 등록돼 있으면 재작업을 먼저 닫을 수 있다
- `docs-lint.py`가 진행 기록 어휘를 부분 문자열로 찾아 "백그라운드"를 "라운드"로 잡았다. 낱말의 시작에서만 맞추고 코드 블록과 인라인 코드 안은 보지 않는다
- `agent-check.py`가 task를 `running`으로 옮긴 직후 "에이전트 없음"을 냈다. 옮긴 뒤 `--grace`분(기본 10) 동안은 알리지 않는다
- `task-execution`이 다시 빌드한 뒤 필터 없는 `docker image prune -f`와 `docker builder prune -f`를 돌리라고 했다. 같은 기계의 다른 프로젝트 이미지와 빌드 캐시까지 지우는 명령이다. Compose 프로젝트 라벨로 걸러 지우고 필터 없는 정리는 돌리지 않는다
- 소유 경로 밖 변경의 처리가 두 문서에서 달랐다(`orchestration`은 기록하고 진행, `git-workflow`는 머지하지 않음). 필요했던 변경이면 소유 경로를 넓히고, 아니면 finding으로 기록하고 머지한 뒤 경로를 소유한 task의 재작업으로 잇는다
- 권한 검사가 막은 명령에 대한 규칙이 없어 서브에이전트가 다른 명령으로 바꿔 다시 시도하거나 리더가 대신 돌렸다. 서브에이전트는 다시 시도하지 않고 "막힌 것"에 적고, 리더는 대신 돌리지 않는다
- 서브에이전트가 `investigator` 말고 자기 복제를 띄우는 것을 막는 문장이 없었다
- 큰 파일을 통째로 읽다 실패하는 것과 `sleep`을 되풀이해 기다리는 것에 대한 지침이 없었다

## [0.5.1] - 2026-12-09

### Fixed

- task 브랜치 이름을 `feature/<run>/<task>`에서 `task/<run>/<task>`로. git은 `feature/<run>` 브랜치가 있으면 그 이름을 앞부분으로 쓰는 브랜치를 만들지 못해서(`cannot lock ref`), `git-workflow`에 적힌 `git worktree add -b feature/<run>/<task>`가 첫 task부터 실패했다. 핫픽스의 `hotfix/<run>/<task>`도 같은 이유로 `task/<run>/<task>`를 쓴다. `orchestration`, `dispatch.md`, code-reviewer, review 템플릿의 브랜치 이름도 같이 고쳤다
- 릴리스 절차의 `gh pr merge --merge`가 대상 없이 불려 지금 체크아웃된 브랜치의 PR을 찾았다. `gh pr merge`와 `gh pr checks`에 브랜치를 인자로 준다
- 릴리스·핫픽스의 `gh pr create`에 `--body`가 없어 대화형이 아닌 실행에서 실패했다. `--title`과 `--body`를 둘 다 준다
- run 시작 절차가 원격이 없는 저장소에서도 `git pull`을 돌리게 적혀 있었다. 원격이 있을 때만 `fetch`·`pull`을 하고, develop이 원격에만 있으면 그것을 따라 만든다
- 워크트리를 만든 직후의 내려 주기 머지를 뺐다. 방금 분기한 브랜치에는 받을 것이 없다. 내려 주기는 이미 있는 워크트리에 바뀐 run 브랜치를 넣을 때만 한다

## [0.5.0] - 2026-12-09

하네스로 돌린 프로젝트의 운영 피드백. 지침과 템플릿에 적힌 지어낸 번역어(시험, 관문, 첫 판, 정본 같은 말)를 에이전트가 그대로 따라 써서 문서와 사용자 보고에 들어왔다. 용어 기준을 `humanizer` 맨 앞에 두고 하네스 자신의 문장도 같은 기준으로 고쳤다.

### Changed

- `humanizer`를 용어 우선으로 다시 썼다. 기준은 한국 개발자가 회의·코드 리뷰·공식 한국어 문서에서 실제로 그렇게 말하는가다. 낱말을 지어내지 않고, 현업이 영어로 부르는 것은 음차하거나 원어로 두고, 코드에 있는 이름은 코드 그대로 쓴다. "쓰지 않는 말" 표(지어낸 번역어와 대응 용어)를 두고 프로젝트에서 새로 나온 말은 여기에 더한다. AI 문체의 표시 표에 없는 상대를 부정하는 강조, 준비 운동, 억지 3항 나열, 빌린 권위, 챗봇 잔재를 더했다
- `humanizer`의 적용 범위 — `docs/` 문서에 더해 코드 주석, 화면 문구, 사용자에게 하는 진행·결과 보고. 보고는 첫 문장에 결론을 쓰고 task ID·지적 번호·상태 값 같은 내부 이름을 쓰지 않는다. `_tasks/`에는 용어 규칙만 적용한다
- backend-developer, frontend-developer, code-reviewer가 `humanizer`를 로드한다
- 에이전트 정의, 스킬, 문서 템플릿, `CLAUDE.template.md`의 용어를 현업 용어로 — 시험 → 테스트, 정본 → 기준 문서, 첫 판 → 첫 버전, 안정판 → 안정 버전, 기동 → 시작, 묶음 → 단위·그룹, 상류 → 업스트림, 비밀값 → 시크릿, 표식 → 마커, 머리글 → 헤더
- doc-reviewer의 형식 지적(trivial)에 지어낸 번역어와 한 개념 두 이름을 넣었다
- architect의 기본 모델을 `fable`에서 `opus`로. 모델 단계는 `haiku` < `sonnet` < `opus`다. `dispatch.md` "모델과 effort" 표에서 architect 행을 뺐고, 다 읽고도 틀린 재투입은 이미 `opus`면 effort를 올린다

## [0.4.1] - 2026-11-24

### Fixed

- `install.sh`가 원본의 `__pycache__`를 대상에 복사하지 않는다. 원본에서 `ledger.py` 등을 돌리며 생긴 `.pyc`가 딸려 가서 설치된 프로젝트의 커밋에 섞였다

## [0.4.0] - 2026-11-23

형상관리 시스템 개발 run(2026-11-10 ~ 11-19)의 운영 피드백과, 에이전트마다 일에 맞는 모델을 쓰게 하는 변경. 결함을 고칠 때마다 전체 시험을 다시 돌려 이틀 가까이 반복했고, 작은 결함까지 완료 전에 고치느라 사흘 가까이 시험이 되풀이됐다. 모든 에이전트가 세션 모델 하나로 돌던 것도 바꿨다.

### Added

- `impact-analyst` 에이전트와 `impact-analysis` 스킬 — 바뀐 파일에서 의존·호출·계약·설정 키·데이터 형식을 따라가 다시 돌릴 시험 범위(부분/전체)를 범위 파일로 낸다. 읽기 전용이고 리더가 부르는 보조라 원장에 task로 올리지 않는다. 수정 뒤 회귀와 인수 시험의 범위는 리더가 직접 정하지 않고 이 범위 파일로 정한다. 테스트 계획에 "영향 지도" 절을 둔다
- 에이전트 정의마다 `model`과 `effort` — architect는 `fable`·high, critic·code-reviewer·security는 `opus`·high, researcher·spec-writer·contract-designer는 `opus`·medium, 구현·devops·verifier·ux-designer·doc-reviewer·impact-analyst는 `sonnet`·high, investigator는 `sonnet`·medium. 리더가 어떤 모델로 돌든 바뀌지 않는다
- `dispatch.md` "모델과 effort" 절 — 에이전트 안의 일의 종류로 task마다 바꾸는 표(원인을 모르는 버그, 동시성·데이터 이전·보안 경계·금액 계산, 바닥 모듈, architect의 결정 뒤 설계 문서, 용어집·레퍼런스, investigator의 위치 조회, 판정 대상을 만든 모델)와 다시 던질 때의 표(건너뛴 실패면 effort를, 다 읽고 틀렸으면 모델을 올린다)
- `ledger.py add`·`set`의 `--model`, `--effort` — task에만 쓰는 값을 원장에 남기고 `brief`·`show`가 보여 준다
- 프론트엔드 스킬 `design-system`, `frontend-design-direction`, `frontend-a11y`, `react-patterns` — ux-designer와 frontend-developer가 로드한다. 두 에이전트의 `tools`에 playwright MCP
- `orchestration/scripts/agent-check.py`와 10분 점검 — 원장의 running task와 서브에이전트 기록을 대조해 일하는 중·멈춤·보고함·에이전트 없음을 낸다
- `task-execution`에 "빌드와 컨테이너 실행" 절 — 스택은 한 세트, 바뀐 서비스만 다시 띄우고, 쓰지 않으면 내린다
- verifier에 "상황에 맞는 시험" — 개발 중에는 규모·성능·부하 시험을 하지 않고, 수정 뒤 회귀는 범위 파일의 단계만 돈다

### Changed

- 심각도를 표준 다섯 단계(Blocker, Critical, Major, Minor, Trivial)로. 표는 `verify-loop` 한 곳에만 있고 찾은 에이전트가 붙인다. 재작업은 blocker·critical·major에만 만들고 `ledger.py`의 `--fixes`도 그 셋만 받는다. minor는 run 보고서 "알려진 문제"로, 형식 지적은 trivial로 문서 정합에서 몰아 고치거나 버린다. `direction-review`와 `security-compliance`의 따로 있던 심각도 표 삭제. critic·security·verifier가 `verify-loop`를 로드한다
- 고치라고 온 결함은 고치는 에이전트가 재작업 전에 심각도를 확인하고 근거로 반박할 수 있다. 리더는 명세와 대조해 맞으면 minor로 내린다
- 인수 판정을 위한 전체 실행은 run에서 한 번. 그 뒤의 고침은 영향 평가로 범위를 정한다
- 무인이거나 goal이 켜져 있으면 예외 없이 사용자를 찾지 않는다. 리더가 정한 것을 사용자 결정으로 적지 않고, 기준을 바꿔 통과로 만들지 않는다

## [0.3.1] - 2026-09-29

0.3.0의 "재작업은 한 번, 두 번째 판정 없음"이 결함을 남긴 채 run을 끝낼 수 있어 되돌림. 막으려던 것은 한 줄 고칠 때마다 비평·리뷰가 다시 도는 판정 반복이고, 고치는 일 자체를 자르는 것이 아니다.

### Changed

- 판정은 문서마다 두 번까지. 1차는 첫 판 전체, 2차는 재작업 뒤 1차 지적의 해소 확인(같은 인스턴스 재개, 새 지적은 회귀·blocker만). 3차는 `ledger.py`가 등록을 거부한다. 2차 뒤 남은 지적은 리더가 같은 에이전트에게 되돌려 보내고 산출물을 직접 대조해 닫는다. 지적은 닫힐 때까지 고친다
- 재작업 task 등록 상한 삭제. 되돌려 보내기는 원래 인스턴스에 `SendMessage`
- 기각(`finding waive`)은 반박이 맞다고 리더가 확인한 지적에만. 안 고쳐진 지적을 넘기는 규칙 삭제. run 보고서 "알고 넘긴 리뷰 지적" 절을 "기각한 리뷰 지적"으로
- 개발이 끝난 뒤 문서를 한 번에 맞추는 정합 task에 비평·리뷰 한 번씩. 문서끼리, 문서와 코드·계약의 정합을 본다
- 지적 번호·비판 번호는 `_tasks/` 안에서만 쓴다. 사용자에게 설명할 때와 `docs/`(run 보고서 포함)에는 내용으로 쓴다. 승인 요청의 비판 요약, run 보고서 템플릿 예시에서 번호와 `_tasks/` 참조 제거
- `docs-lint.py`가 run 보고서(`docs/runs/`)도 검사한다
- critique·review 템플릿에 "2차 확인" 절과 라운드 행 복원. critic·doc-reviewer·code-reviewer·security 정의, `verify-loop`, `direction-review`, `task-execution`, `orchestration`, `dispatch`, `split`, `unattended`, README, `CLAUDE.template.md`에 반영

## [0.3.0] - 2026-09-29

agent-sdk 개발 run(2026-09-24 ~ 09-27)의 운영 피드백 반영. 만드는 일보다 판정하는 일이 아홉 배 많았고, 문서 커밋이 코드 커밋의 네 배였다. 판정 횟수를 기계적으로 묶고, `docs/`와 `_tasks/`의 경계를 스크립트로 강제한다.

### Added

- `design-docs/scripts/docs-lint.py` — `docs/` 경계 검사. task ID, finding·비판 번호, 라운드, 에이전트 이름, `_tasks/` 경로, "재작업·반영" 어휘, 템플릿 안내문 잔재, YAML 머리말, 작성자·버전 표를 위반으로, 깨진 상대 링크를 경고로 낸다. `code` 모드는 문서 참조만 있고 설명이 없는 코드 주석(`# BR-04`, `// FSD §3.2 참조`)을 잡는다
- `ledger.py set <문서 task> done`이 `docs-lint.py`를 자동으로 돌리고 위반이 있으면 done을 거부한다. `--skip-docs-check`는 `--because`와 함께만
- `ledger.py`가 같은 대상에 두 번째 판정 task(에이전트별)와 두 번째 재작업 task의 등록을 거부한다. minor finding은 `--fixes`에 넣을 수 없다
- 원장 전이 `failed → done`(중단 종료)
- `design-docs`에 "정본은 한 곳" 표 — 규칙은 문서 하나에만 적고 나머지는 링크. 옮겨 적으면 doc-reviewer의 major(정본 중복), critic의 모순 항목
- PRD 인수 조건마다 출처 표시 `(원문)` / `(보강)`. 사용자 요구는 원문 조건뿐이고, 보강 조건은 사용자에게 묻지 않고 리더가 정리한다. 추적 표에 인수 조건 열 추가
- 리더가 에이전트 종류마다 첫 호출 뒤 기록에서 정의의 스킬이 실제로 로드됐는지 확인한다
- `task-execution`에 "산출물의 경계" 절 — `docs/`에 작업 기록을 남기지 않고, 코드 주석은 그 자리에서 이해되게 쓴다
- 문서 정합 task — 모든 구현 task가 끝나면 구현 보고서의 "명세에 없어 내가 정한 것"(레벨 2)과 판정의 minor를 문서에 한 번에 옮긴다. 판정을 붙이지 않고 리더가 diff와 `docs-lint.py`로 확인
- 리더 규칙 — 대화 중에는 파일 수정·커밋·푸시를 하지 않고 답만 한다. 에이전트 보고를 사용자에게 옮기기 전에 파일로 확인한다. `add` 전에 `show`로 ID를 확인한다. 재작성 task는 사용자가 요구할 때만

### Changed

- 판정은 문서 첫 판에 critic 비평과 doc-reviewer 리뷰 각 한 번. 전체를 한꺼번에 본다. 재작업은 한 번이고 두 번째 판정은 없다. 리더가 재작업 보고서의 ID별 설명을 파일과 대조해 finding을 닫고, 남은 것은 waive하고 run 보고서 "문제가 있는 것"에 적는다. `verify-loop`, `direction-review`, critic·doc-reviewer·code-reviewer·security 정의, critique·review 템플릿에서 round 2 절차 삭제. "이전 라운드" 절을 "다 봤는가" 절로
- 코드는 테스트·타입 검사·린트 통과가 완료 판정이고 리더가 워크트리에서 직접 돌린다. code-reviewer는 사용자가 요구했을 때, security 검토는 인증·시크릿·외부 호출·개인정보에 닿는 코드일 때만 한 번
- 구현 착수 조건 — "입력 문서의 리뷰가 모두 끝나야"에서 "구조 결정이 확정되고 입력 문서의 첫 판이 `feature/<run>`에 있으면"으로. 의존은 산출물 task에 걸고 판정 task에 걸지 않는다. 산출물 확인 뒤 바로 머지하고 판정은 머지 뒤에 돈다. 판정으로 문서가 바뀌면 구현 task에 `SendMessage`로 알린다
- 결정 기록이 확정되기 전에는 그 결정을 옮겨 적는 하위 문서 task를 던지지 않는다
- 구현 중에는 문서를 고치지 않는다. 계약에 없는 필드·문구·엣지 케이스·수치는 코드와 테스트에서 정하고 보고서에 적는다. "막힌 것"은 구조 결정 공백, 동작 자체의 부재, 문서 간 모순 셋만. `task-execution`, `backend-work`, `frontend-work`, `interface-contract`, `plan-and-check`, backend-developer·contract-designer 정의, `design-docs` 결정 레벨 표
- 형식 지적(링크, 문체, 제목, ID 표기, 볼드·번호 개수, 작업 흔적)은 전부 minor. 재작업 사유가 아니다. doc-reviewer 원칙 8~10을 minor로 내림
- 커밋 메시지의 `Task:`·`Rework:` 꼬리표 삭제. 어느 run·task의 커밋인지는 브랜치 이름과 머지 커밋이 말한다
- 워크트리를 만들면 의존성 설치(선택 의존성 포함)와 기준선 테스트까지가 한 절차
- 직접 모드에서 판정 에이전트를 붙이지 않는다. 코드면 리더가 테스트를, 문서면 `docs-lint.py`를 돌린다
- `CLAUDE.template.md`, `README.md` — 위 규칙 반영

### Fixed

- `ledger.py` — `--fixes`가 있는데 `target`이 없는 task를 `done`으로 옮기면 `KeyError`로 죽던 것

## [0.2.0] - 2026-09-24

### Added

- 에이전트 14종. task 종류 하나에 에이전트 하나. 만드는 쪽 `researcher`, `architect`, `spec-writer`, `ux-designer`, `contract-designer`, `security`, `backend-developer`, `frontend-developer`, `devops`, `verifier`. 판정하는 쪽 `critic`, `doc-reviewer`, `code-reviewer`. 조사자 `investigator`. `executor`와 `reviewer`는 없앰
- `task-execution` 스킬 — 산출물을 만드는 에이전트 전부가 로드하는 공통 규칙. 시킨 것만, 워크트리와 소유 경로, 결정 레벨, 진행 중 보고서 갱신, 재개, 발견한 버그, 조사 위임, 재작업, 보고, 멈춰야 하는 신호
- `humanizer` 스킬 — 문서를 사람이 쓴 것처럼 쓰는 규칙. 문장, 넣지 않는 것, 구조, 문서 종류별 차이, 쓴 뒤 점검. 문서를 쓰는 에이전트 8개와 doc-reviewer·critic이 로드하고, doc-reviewer는 어긋나면 finding
- `security-compliance` 스킬과 `security` 템플릿(`docs/design/security.md`, 요건 번호 `S-nn`) — 데이터 분류, 적용 규제, 위협 모델, 보안 요건, 설계 강제 항목, 검증 방법. 그리고 아키텍처·계약·데이터 모델·코드·CI의 보안 검토 항목
- 문서 템플릿 31종 (`design-docs/templates/`) — 절마다 작성 안내와 작성 예가 있는 사람이 쓰는 문서 틀. FSD마다 하나 쓰는 설계 문서(`design`, architect)와 라이브러리·SDK 공개 인터페이스 정의서(`interface`) 포함. `docs/` 문서에는 YAML 머리말도 작성자·작성일·버전·검토자 표도 두지 않는다. 문서 첫머리에는 제목과 참고 문서만
- `docs/`와 `_tasks/`의 경계 — `docs/`는 결정된 것을 사람에게 보고·공유하는 문서. 진행 상태, 라운드, 지적 대응, task ID·run 이름·에이전트 이름·finding 번호, 작업 요약은 넣지 않는다. 제목은 "주제 + 문서 종류" 명사구, 추적 ID는 표와 절 제목에만, 다른 문서 언급은 상대 경로 링크. doc-reviewer가 어긋나면 finding
- 문서 순서 — PRD → (UX) → FSD → 설계 → API 명세·인터페이스·데이터 모델 → (디자인 시스템) → 구현. 계약은 설계 문서에서 도출된다
- `ux-design` 스킬 — UX 설계(역할·작업, 정보 구조, 내비게이션, 화면 목록, 흐름, 레이아웃 골격, 상호작용, 상태, 접근성)와 디자인 시스템. 문서 순서는 PRD → UX 설계 → FSD → 디자인 시스템 → 프론트엔드
- 결정 레벨 — L1 구조(architect), L2 명세·설계(spec-writer, ux-designer, contract-designer, security), L3 구현(구현 에이전트). 구현 에이전트는 L3만 정하고 L1·L2 결함은 "막힌 것"으로 올린다
- `install.sh` — 대상 프로젝트에 에이전트·스킬 복사, `CLAUDE.md` 하네스 절 삽입·갱신, `settings.json`과 `.mcp.json` 합치기, `.gitignore`. 사용자가 경로를 말하면 리더가 돌린다
- `CLAUDE.template.md` — 설치 대상 프로젝트에 들어가는 run 규칙
- `.mcp.json` — context7을 플러그인이 아니라 MCP 서버로 등록. 에이전트 `tools`는 `mcp__context7`

### Changed

- 원장 — 리뷰·비평·재작업·보안 검토는 상태가 아니라 task다. 리더가 `add`로 만들고 `--target`으로 대상을, 재작업은 `--fixes`로 고칠 finding을 가리킨다. `kind` 대신 `agent`. 상태는 `pending / ready / running / done / failed` 다섯. 고치기로 한 finding이 open이면 재작업은 done이 안 된다. `reopen` 삭제, `brief` 추가(브리프에 옮길 필드와 의존 task 경로)
- `orchestration` — 리더가 task와 task를 잇는다. 산출물이 나오면 비평·리뷰 task를, 지적이 나오면 재작업 task를 만들고, 뒤 task는 리뷰 task에 의존을 건다. 문서는 critic 비평과 doc-reviewer 판정을 통과한 뒤에만 구현에 들어간다. 무인 모드에서 결정은 사용자에게 돌리지 않고 조사 → architect → critic → 리더 순으로 정한다. 재작업 상한·inconclusive·failed 처리는 리더가 한다. 동시에 도는 서브에이전트는 5개까지. 브리프의 SKILLS 절과 종류→스킬 표 삭제. round 2 리뷰와 재작업은 원래 인스턴스를 재개한다
- `critic` — 문서가 나올 때마다 내용을 비평한다. 과잉 설계, 불필요한 기술, 근거 부족, 누락, 모순, 요구 대비. `direction-review`에 문서 종류별 확인 항목
- 리뷰 — `doc-reviewer`는 템플릿 절·입력 문서 항목·참조 ID·결정 레벨을 대조하고, `code-reviewer`는 테스트·빌드 실행과 3-dot diff, 계약 대조, 경계면을 본다. 내용 비평은 하지 않는다
- `git-workflow` — 커밋 한 줄 요약은 50자 안, 무엇이 바뀌었는지만. 경위·ID 나열 금지. GitFlow(`main`·`develop`·`feature/<run>`·`release/<version>`·`hotfix/<run>`)와 task별 worktree(`.worktrees/<task>`, `feature/<run>/<task>`). 만드는 에이전트는 자기 worktree에서만 커밋하고 머지·푸시는 리더가 한다. 재작업은 대상 task의 worktree를 그대로 쓴다. run 끝에 `gh pr create` → `gh pr checks --watch` → `gh pr merge --merge`. 커밋 메시지에 `Task: <run>/<task>`. 릴리스·핫픽스·롤백 절차
- `unattended` — 사용자에게 돌리는 대체 규칙을 없앰. 항상 멈추는 것은 배포·외부 전송뿐
- `design-docs` — 문서 목록의 쓰는 쪽을 에이전트 이름으로. `security` 행 추가. 결정 레벨 표. `decided_by`의 `executor`를 `developer`로
- `architecture`, `research`, `interface-contract`, `completion-evidence`, `plan-and-check`, `spec-authoring` — 형식 블록을 템플릿 참조로. 기술 스택은 계층마다 버전과 고른 이유, 결정 기록 번호를 적는다
- 이 저장소의 `CLAUDE.md` — 하네스 소스를 고칠 때는 run 규칙을 적용하지 않는다
- `.claude/settings.json` — 마켓플레이스(claude-plugins-official, ponytail)와 플러그인(`ponytail@ponytail`, `frontend-design@claude-plugins-official`) 설정. 설치 스크립트가 대상 프로젝트에 합친다
- `README.md` — 에이전트 14종·스킬 20종 표, 원장 명령, 설치 절, 디렉터리 구조

## [0.1.1] - 2026-09-21

### Fixed

- `design-docs` — 요구사항과 기능 명세를 `docs/spec/` 한 칸에 묶던 것을 둘로 나눔. PRD는 요구사항 정의서(`docs/prd/<제품>.md`, 요구사항마다 `REQ-nn`), FSD는 기능 명세서로 요구사항마다 파일 하나(`docs/fsd/<제품>/REQ-nn-<주제>.md`), 안에서 요구사항을 기능(`FN-nn`)으로 나누고 기능마다 상세. 두 문서의 골격과 ID 체계(`REQ`·`NFR`·`FN`·`SCR`·`BR`·`MSG`) 추가. `docs/spec/` 폐지
- `spec-authoring` — PRD 절차와 FSD 절차(요구사항 → 기능 분해 → 기능별 상세)를 나누고 FSD 완성도 점검 추가
- `orchestration` — 골격이 있는 문서 task의 완료 기준에 "골격 절 전부 충족, 추적 표 누락 0"을 붙이는 규칙. PRD와 FSD는 별도 task, FSD는 REQ마다 하나. 받은 문서 판정표를 PRD/FSD 기준으로
- `critic`, `direction-review`, `frontend-work`, `README.md` — `FR` 예시를 `REQ`·`SCR` 기준으로

## [0.1.0] - 2026-09-21

초기 버전.

### Added

- `orchestration` 스킬 — 리더(메인 세션)가 쓰는 절차. 요청 분석, task 분할 계획, critic 비판과 사용자 승인, 서브에이전트 분배, 산출물 기반 완료 판정, 재작업 루프(2회 상한), 중단 재개 3경로. 참고 문서 4종(`intake`, `split`, `dispatch`, `ledger-format`)
- 원장 스크립트 `ledger.py` — task 상태 전이 강제, 동시 실행 task 간 소유 경로 겹침 검사, 승인 게이트. 파이썬 표준 라이브러리만 사용
- 에이전트 5종 — `executor`, `reviewer`, `critic`, `architect`, `investigator`
- 서브에이전트 규율 스킬 6종 — `design-docs`, `plan-and-check`, `completion-evidence`, `verify-loop`, `direction-review`, `architecture`
- 작업 스킬 6종 — `spec-authoring`, `interface-contract`, `research`, `backend-work`, `frontend-work`, `debugging`
- 선택 스킬 3종 — `git-workflow`, `ci-cd`, `bugfix-followup`
- 무인 모드 스킬 `unattended`
- 운영 규약 `CLAUDE.md`

[0.2.0]: https://github.com/ozplayground/oz-harness/releases/tag/v0.2.0
[0.1.1]: https://github.com/ozplayground/oz-harness/releases/tag/v0.1.1
[0.1.0]: https://github.com/ozplayground/oz-harness/releases/tag/v0.1.0
