# 원장 형식 — tasks.json

`scripts/ledger.py`로만 읽고 쓴다. 아래는 필드의 의미다.

```json
{
  "run": "order-page",
  "request": "주문 조회 화면과 API",
  "created": "2026-09-14 23:10",
  "status": "planning | approved | running | done",
  "given": ["docs/order-fsd.md"],
  "wanted": ["주문 조회 화면", "주문 API"],
  "gaps": [
    {"id": "G1", "kind": "decision | artifact | contract", "item": "기술 스택", "resolution": "user: Next.js + Fastify"}
  ],
  "tasks": [
    {
      "id": "T2",
      "title": "주문 API",
      "agent": "backend-developer",
      "paths": ["src/api/orders/**", "tests/api/orders.*"],
      "depends_on": ["T1"],
      "acceptance": ["T1 규격대로 GET/POST /orders 동작", "tests/api/orders.test.ts 통과"],
      "status": "pending | ready | running | done | failed | cancelled",
      "round": 0,
      "attempts": 1,
      "agent_id": "a0080f787e6d41076",
      "findings": [
        {"id": "T2-F1", "severity": "blocker | critical | major | minor | trivial", "text": "...", "status": "open | resolved | waived"}
      ],
      "report": "_tasks/order-page/reports/T2.md"
    },
    {
      "id": "T2-R1",
      "title": "T2 코드 리뷰",
      "agent": "code-reviewer",
      "target": "T2",
      "round": 1,
      "paths": ["_tasks/order-page/reviews/T2-r1.md"],
      "depends_on": ["T2"],
      "acceptance": ["verdict 하나, finding마다 재현"],
      "status": "pending"
    },
    {
      "id": "T2-W1",
      "title": "T2 재작업",
      "agent": "backend-developer",
      "target": "T2",
      "fixes": ["T2-F1"],
      "round": 1,
      "paths": ["src/api/orders/**", "tests/api/orders.*"],
      "depends_on": ["T2-R1", "T2"],
      "acceptance": ["T2 완료 기준 전부", "T2-F1 해소"],
      "status": "pending"
    }
  ],
  "log": [
    {"at": "2026-09-14 23:12", "event": "T2 running→done", "because": "reports/T2.md 완료 기준 표 확인"},
    {"at": "2026-09-14 23:20", "event": "T3 edit: paths [src/web/**] → [src/web/**, tests/web/**]", "because": "테스트 경로가 빠졌다"}
  ]
}
```

## 필드

| 필드 | 뜻 |
|---|---|
| `agent` | 이 task를 맡는 에이전트. 리더는 이 이름으로 `Agent`를 부른다 |
| `target` | 비평·리뷰·보안 검토·재작업이 대상으로 삼는 task. `add`가 `depends_on`에 자동으로 넣는다 |
| `fixes` | 재작업이 고칠 finding 번호. 대상 task에 기록된 blocker·critical·major여야 하고(minor·trivial은 거부), 전부 resolved 또는 waived여야 done이 된다. 단 같은 대상의 2차 판정 task(`round` 2)가 닫히지 않은 채 원장에 있으면 open이어도 done이 된다. 해소 확인은 그 판정이 하고, 리더가 결과를 보고 `finding resolve`한다 |
| `model`, `effort` | 이 task만 에이전트 정의의 기본값과 다르게 돌릴 때 적는다(`add`와 `set`의 `--model`, `--effort`). 없으면 정의의 기본값이다. 리더는 이 값을 `Agent`의 `model`, `effort`에 넘긴다. `set`에 `default`를 주면 지운다 |
| `round` | 같은 대상에 같은 에이전트의 몇 번째 task인지. `add`가 센다. 산출물 task는 0. 판정은 대상마다 두 번까지이므로 3을 만들려는 `add`는 거부된다. 취소된 task는 세지 않는다 |
| `findings` | 산출물을 만든 task에 기록한다. 리뷰 task가 아니라 대상 task에 |
| `attempts` | running으로 옮긴 횟수 |
| `agent_id` | 지금 이 task를 맡은 서브에이전트의 id. `set <id> running --agent-id <id>`로 적는다(없어도 된다). `agent-check.py`가 이것으로 에이전트와 task를 잇고, 없으면 브리프 글에서 task 번호를 찾는다. `--agent-id` 없이 다시 running으로 옮기면 지워진다 |

`ledger.py brief <id>`가 브리프에 옮길 필드(완료 기준, 경로, 의존 task의 산출물·보고서 경로, 대상 task의 open finding, 워크트리 경로, 있으면 `model`·`effort`)를 JSON으로 뽑는다.

## 상태

| task 상태 | 뜻 | 누가 바꾸나 |
|---|---|---|
| `pending` | 의존이 아직 안 풀림 | `ready` 명령이 자동으로 |
| `ready` | 지금 던질 수 있음 | `ready` 명령 |
| `running` | 에이전트가 돌고 있음 | 리더, 던진 직후 |
| `done` | 리더가 산출물을 확인함(코드면 보고서의 테스트 결과, 문서면 docs 경계 검사 통과). 판정 결과는 finding으로 남는다 | 리더 |
| `failed` | 실패·중단. `ready`로 되돌려 재투입하거나, 더 진행하지 않으면 `done`으로 닫는다(중단 종료) | 리더 |
| `cancelled` | 하지 않기로 함. 만든 것이 없거나 버린다. pending·ready·running·failed에서 갈 수 있다 | 리더, `cancel` 명령 |

`done`과 `cancelled`는 닫힌 상태다. 닫힌 task는 경로 겹침 검사에서 빠지고, 고칠 수 없고, 전부 닫히면(그중 `done`이 하나라도 있으면) run이 `done`이 된다. 의존을 풀어 주는 것은 `done`뿐이다. 닫히지 않은 task가 취소된 task에 의존하면 `validate`가 오류로 보고한다.

요구가 바뀌어 다시 계획할 task는 `set <id> pending --because "..."`로 되돌린다. ready·running·failed에서 갈 수 있고, running·failed에서는 `--because`가 필수다. 의존이 전부 done이면 다음 `ready` 명령이 다시 ready로 올린다.

## task를 고치고 취소한다

`tasks.json`을 손으로 고치지 않는다. 등록한 task가 틀렸으면 `edit`, 필요 없어졌으면 `cancel`을 쓴다. 둘 다 `--because`가 필수이고 log에 남는다.

| 명령 | 하는 일 |
|---|---|
| `edit <run> <id> [--title] [--paths] [--accept] [--depends] [--agent] --because "..."` | 준 필드를 통째로 바꾼다. 값의 형식은 `add`와 같다(`--paths a/**,b.md`, `--accept`는 기준마다 한 번씩, `--depends T1,T2`, `--depends ""`는 의존을 비움). 대상이 있는 task는 `add`처럼 대상이 의존에 늘 남는다 |
| `cancel <run> <id> --because "..."` | `cancelled`로 닫는다 |

`edit`의 제약:

- 닫힌 task(done, cancelled)는 거부한다.
- running인 task는 `--title`과 `--paths`만 고칠 수 있다(소유 경로를 넓히는 경우). 바뀐 내용은 일하는 에이전트에게 리더가 따로 알린다.
- 고친 결과로 `validate` 오류(없는 의존, 사이클, 경로 겹침, 취소된 task에 의존, 빈 경로·기준)가 새로 생기면 반영하지 않는다. 고치기 전부터 있던 오류는 막지 않는다.
- 대상이 있는 task(판정·재작업)와, 닫히지 않은 재작업이 걸린 task는 `--agent`를 바꿀 수 없다. 취소하고 다시 등록한다.
- ready인 task의 의존을 아직 done이 아닌 task로 바꾸면 pending으로 돌아간다.

`cancel`의 제약: 닫히지 않은 다른 task가 이 task에 의존하거나 이 task를 `target`으로 삼고 있으면 거부하고 그 번호를 보여 준다. 의존은 `edit --depends`로 먼저 떼고, 판정·재작업처럼 이 task를 대상으로 삼은 task는 먼저 취소한다.

## 경로 겹침

`validate`는 닫히지 않았고 의존으로 순서가 정해지지 않은 두 task의 소유 경로가 겹치면 오류를 낸다. 경로는 `/`로 가른 조각 단위로 비교하고 glob 문법(`*`, `**`, `?`, `[...]`)을 해석한다.

| 쌍 | 판정 |
|---|---|
| `src/api/**` ↔ `src/api/orders/**`, `src/**` ↔ `src/x/y.ts`, `tests/api/orders.*` ↔ `tests/api/orders.test.ts` | 겹침 |
| `src/Form.tsx` ↔ `src/FormShell.tsx`, `docs/a/**` ↔ `docs/ab/**`, `docs/fsd/REQ-0[0-5]*.md` ↔ `docs/fsd/REQ-0[6-9]*.md` | 안 겹침 |
| `src/api` ↔ `src/api/orders/a.ts` | 겹침. 마지막 조각이 글자 그대로의 이름이면 디렉터리일 수 있어 그 아래 전부를 가진 것으로 본다 |
| `src/components/Order*` ↔ `src/components/OrderForm/index.tsx` | 안 겹침. `*`나 `?`가 있는 마지막 조각은 그 층의 이름만 고른다. 디렉터리 아래까지 가지려면 `Order*/**`를 적는다 |

`[id]`처럼 대괄호가 든 조각은 glob의 글자 집합으로도, 글자 그대로의 이름으로도 읽어 보고 하나라도 맞으면 겹침으로 본다. `a**b`처럼 `**`가 다른 글자와 붙은 조각은 판정하지 않고 겹침으로 본다. 경로는 쉼표로 가르므로 `{a,b}` 형식은 쓸 수 없다.

리뷰·비평·재작업은 상태가 아니라 task다. 뒤 task는 산출물 task에 의존을 걸고, 판정 task에는 걸지 않는다. 판정은 대상마다 두 번까지(1차 전체, 2차 해소 확인)이고 그 뒤는 리더가 직접 닫는다. 문서 task의 `done`은 `docs/` 경계 검사를 통과해야 한다(`set`이 자동으로 돌린다).

run이 `planning`일 때 `ready`가 되는 것은 researcher, architect, security, spec-writer, critic, doc-reviewer task뿐이다.

`given`·`wanted`·`gaps`는 `init` 뒤 리더가 한 번 채워도 된다. `tasks`와 `status`는 반드시 스크립트 명령으로만 바꾼다.

## run 디렉토리의 나머지

notes는 덧붙이기만 하고 항목마다 날짜와 출처(사용자 / 리더 / T2 / critic P-C1)를 적는다. run이 끝나도 지우지 않는다.
