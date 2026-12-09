#!/usr/bin/env python3
"""task 원장(ledger) 도구. 표준 라이브러리만 사용한다.

원장은 `_tasks/<run>/tasks.json` 하나다. 이 스크립트는 그 파일을
읽고 쓰는 유일한 경로이며, 상태 전이·의존 해소·경로 겹침을 기계적으로 판정한다.

사용법:
  ledger.py init     <run> --request "요청 한 줄"
  ledger.py add      <run> <id> --agent <에이전트> --title T --paths a/**,b.md
                     [--depends T1,T2] [--accept "기준1" --accept "기준2"] [--because "근거"]
                     [--target T1] [--fixes T1-F1,T1-F2] [--model <모델>] [--effort <단계>]
                       target: 리뷰·비평·재작업·보안 검토가 대상으로 삼는 task
                       fixes : 재작업이 고칠 finding ID (대상 task에 기록된 것)
                       model : 이 task만 에이전트 정의의 기본 모델과 다르게 돌릴 때. Agent 도구의 model 값
                       effort: 이 task만 정의의 기본 effort와 다르게 돌릴 때. low|medium|high|xhigh|max
  ledger.py edit     <run> <id> [--title T] [--paths a/**,b.md] [--accept "기준1" --accept "기준2"]
                     [--depends T1,T2] [--agent <에이전트>] --because "이유"
                       등록한 task를 고친다. 값의 형식은 add와 같고, 준 필드는 통째로 바뀐다(--depends ""는 의존을 비운다).
                       닫힌 task(done, cancelled)는 거부. running이면 --title과 --paths만 고칠 수 있다.
                       고친 결과로 validate 오류(없는 의존, 사이클, 경로 겹침 등)가 새로 생기면 반영하지 않는다
  ledger.py cancel   <run> <id> --because "이유"
                       pending·ready·running·failed → cancelled. 닫히지 않은 task가 이 task에 의존하거나
                       이 task를 target으로 삼고 있으면 거부한다
  ledger.py validate <run>          # 스키마·의존 사이클·취소된 task에 걸린 의존·닫히지 않은 task 간 경로 겹침 검사
  ledger.py ready    <run>          # 의존이 모두 done인 task 목록 (투입 대상). 승인 전에는 조사·구조·보안 요건·명세·비평·문서 리뷰만
  ledger.py set      <run> <id> <status> [--note "..."] [--because "근거"] [--skip-docs-check] [--model <모델>] [--effort <단계>]
                     [--agent-id <id>]
                       --model, --effort: 재투입하면서 모델이나 effort를 바꿀 때. default를 주면 정의의 기본값으로 되돌린다
                       --agent-id: running으로 옮길 때 던진 서브에이전트의 id를 task에 적는다(agent-check.py가 쓴다).
                                   주지 않고 running으로 옮기면 앞서 적힌 id는 지운다
                       문서 task(paths가 docs/)를 done으로 옮기면 docs-lint.py가 자동으로 돈다.
                       위반이 있으면 done이 되지 않는다. --skip-docs-check는 --because와 함께만
  ledger.py finding  <run> <id> add <fid> <blocker|critical|major|minor|trivial> "내용"      # id = 산출물을 만든 task
  ledger.py finding  <run> <id> resolve|waive <fid> [--note "..."]
  ledger.py brief    <run> <id>     # 브리프에 옮길 것: task 필드와 의존 task의 산출물·보고서 경로
  ledger.py show     <run> [--paths]
  ledger.py approve  <run>          # planning → approved (승인 뒤 리더가 호출)

상태: pending → ready → running → done
                        running → failed → ready (재투입)
                        running → failed → done  (중단 종료. 만든 것까지로 닫는다)
                        running → ready (생성 거부 시 큐로 되돌림)
      ready·running·failed → pending (재계획. running·failed에서는 --because 필수)
      pending·ready·running·failed → cancelled (cancel 명령으로만)
done과 cancelled는 닫힌 상태다. 닫힌 task는 경로 겹침 검사에서 빠지고, 전부 닫히면(done이 하나라도 있으면) run이 끝난다.
cancelled는 의존을 풀어 주지 않는다. 취소된 task에 의존하는 닫히지 않은 task는 validate가 오류로 보고한다.

리뷰·비평·재작업은 상태가 아니라 task다. 리더가 add로 만들고 --target으로 대상을 가리킨다.

기계적으로 막는 것:
  - 판정(critic·doc-reviewer·code-reviewer·security 검토)은 대상마다 에이전트별 최대 두 번
    (1차: 첫 버전 전체, 2차: 재작업 뒤 해소 확인). 세 번째 add는 거부. 그 뒤는 리더가 직접 확인한다.
    취소된 판정 task는 세지 않는다
  - --fixes에는 심각도 blocker·critical·major finding만 넣을 수 있다 (minor·trivial은 완료 전 고침이 아니다)
  - 재작업 task의 done은 --fixes의 finding이 전부 resolved·waived여야 한다. 단 같은 대상의 2차 판정 task가
    닫히지 않은 채 원장에 있으면 open이어도 허용한다(해소 확인은 그 판정이 한다)
  - 문서 task의 done은 docs/ 경계 검사(design-docs/scripts/docs-lint.py)를 통과해야 한다
"""
from __future__ import annotations

import argparse
import datetime as _dt
import functools
import json
import os
import sys

ROOT = os.environ.get("ORCHESTRATION_ROOT", os.getcwd())
STATUSES = ["pending", "ready", "running", "done", "failed", "cancelled"]
# set 명령이 허용하는 전이. cancelled로 가는 길은 여기에 없다. cancel 명령이 걸린 task를 확인하고 옮긴다.
TRANSITIONS = {
    "pending": {"ready"},
    "ready": {"running", "pending"},
    "running": {"done", "failed", "ready", "pending"},
    "failed": {"ready", "done", "pending"},
    "done": set(),
    "cancelled": set(),
}
# 닫힌 상태. 더 돌지 않으므로 경로 겹침과 run 종료 판정에서 같이 다룬다. 의존을 풀어 주는 것은 done뿐이다.
CLOSED = {"done", "cancelled"}
AGENTS = [
    "researcher", "architect", "spec-writer", "ux-designer", "contract-designer", "security",
    "backend-developer", "frontend-developer", "devops", "verifier",
    "critic", "doc-reviewer", "code-reviewer",
]
JUDGES = {"critic", "doc-reviewer", "code-reviewer"}   # 산출물을 고치지 않는다. target이 있어야 한다 (critic의 계획 비판은 예외)
DOCS_LINT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "design-docs", "scripts", "docs-lint.py")
# 승인 전에도 돌 수 있다. 보안 요건과 PRD는 아키텍처보다 먼저 나와야 하므로 security와 spec-writer도 여기에 든다.
PLANNING_AGENTS = {"researcher", "architect", "security", "spec-writer", "critic", "doc-reviewer"}
# 심각도는 표준 다섯 단계(Blocker, Critical, Major, Minor, Trivial)다. 기준은 verify-loop 스킬의
# 표 한 곳에만 있다. 완료 전에 고쳐 재작업을 일으키는 것은 blocker, critical, major다.
SEVERITIES = ["blocker", "critical", "major", "minor", "trivial"]
FIX_SEVERITIES = {"blocker", "critical", "major"}

# 에이전트 정의의 기본값 대신 이 task에만 쓰는 값. 없으면 정의를 따른다.
OVERRIDES = ("model", "effort")
EFFORTS = ["low", "medium", "high", "xhigh", "max"]


def severity_of(finding: dict) -> str:
    return str(finding["severity"]).lower()
RUN_STATUSES = ["planning", "approved", "running", "done"]


def now() -> str:
    return _dt.datetime.now().strftime("%Y-%m-%d %H:%M")


def path_of(run: str) -> str:
    return os.path.join(ROOT, "_tasks", run, "tasks.json")


def load(run: str) -> dict:
    p = path_of(run)
    if not os.path.exists(p):
        sys.exit(f"원장이 없다: {p}  (ledger.py init {run} 먼저)")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def save(run: str, data: dict) -> None:
    p = path_of(run)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, p)


def log(data: dict, event: str, because: str | None = None) -> None:
    entry = {"at": now(), "event": event}
    if because:
        entry["because"] = because
    data.setdefault("log", []).append(entry)


def task_of(data: dict, tid: str) -> dict:
    for t in data["tasks"]:
        if t["id"] == tid:
            return t
    sys.exit(f"task 없음: {tid}")


def find(data: dict, tid: str) -> dict | None:
    return next((t for t in data["tasks"] if t["id"] == tid), None)


# ---------- 경로 겹침 ----------

def _prefix(pattern: str) -> str:
    """glob 문자가 나오기 전까지의 리터럴 접두어. 'src/api/orders/**' → 'src/api/orders/'"""
    out = []
    for ch in pattern:
        if ch in "*?[":
            break
        out.append(ch)
    return "".join(out)


def _segments(pattern: str) -> list:
    """경로를 '/'로 가른 조각들. 빈 조각과 '.'은 버린다. './src//a/' → ['src', 'a']"""
    return [s for s in pattern.split("/") if s not in ("", ".")]


def _meet(a, b, star, same) -> bool:
    """두 패턴 열에 같이 맞는 열이 있는가. star 항목은 0개 이상을 받고, 나머지 항목은 same이 참인 상대 하나와 맞는다.
    경로에서는 조각의 열('**'가 star)에, 조각 안에서는 글자의 열('*'가 star)에 쓴다."""
    memo = {}

    def go(i, j):
        if (i, j) not in memo:
            if i == len(a) and j == len(b):
                r = True
            elif i < len(a) and a[i] == star:
                r = go(i + 1, j) or (j < len(b) and go(i, j + 1))
            elif j < len(b) and b[j] == star:
                r = go(i, j + 1) or (i < len(a) and go(i + 1, j))
            elif i == len(a) or j == len(b):
                r = False
            else:
                r = same(a[i], b[j]) and go(i + 1, j + 1)
            memo[(i, j)] = r
        return memo[(i, j)]

    return go(0, 0)


def _tokens(seg: str, classes: bool) -> tuple:
    """조각을 글자 단위 항목으로 바꾼다. '*'는 그대로 두고, 한 글자를 받는 항목은 (부정 여부, 글자 집합)으로,
    아무 글자나 받는 '?'는 None으로 적는다. classes가 거짓이면 '['를 글자 그대로 읽는다."""
    out, i = [], 0
    while i < len(seg):
        ch = seg[i]
        end = -1
        if ch == "[" and classes:
            # 닫는 ']'를 찾는다. '[]...]'와 '[!]...]'의 첫 ']'는 집합에 든 글자다
            j = i + 1
            if seg[j:j + 1] in ("!", "^"):
                j += 1
            if seg[j:j + 1] == "]":
                j += 1
            end = seg.find("]", j)
        if end >= 0:
            body = seg[i + 1:end]
            negated = body[0] in "!^"
            if negated:
                body = body[1:]
            chars, k = set(), 0
            while k < len(body):
                if k + 2 < len(body) and body[k + 1] == "-":
                    chars.update(chr(c) for c in range(ord(body[k]), ord(body[k + 2]) + 1))
                    k += 3
                else:
                    chars.add(body[k])
                    k += 1
            out.append((negated, frozenset(chars)))
            i = end + 1
            continue
        out.append("*" if ch == "*" else None if ch == "?" else (False, frozenset(ch)))
        i += 1
    return tuple(out)


def _char_meet(x, y) -> bool:
    """한 글자를 받는 두 항목에 같이 맞는 글자가 있는가."""
    if x is None or y is None:
        return True
    (nx, cx), (ny, cy) = x, y
    if nx and ny:
        return True
    if nx:
        return bool(cy - cx)
    if ny:
        return bool(cx - cy)
    return bool(cx & cy)


def _seg_overlap(a: str, b: str) -> bool:
    """두 조각 패턴에 같이 맞는 이름이 있는가. '[id]'는 glob의 글자 집합일 수도, 글자 그대로의 이름일 수도
    있어서(Next.js 라우트) 두 가지로 다 읽어 보고 하나라도 맞으면 겹친다고 본다."""
    if a == b:
        return True
    return any(_meet(ta, tb, "*", _char_meet)
               for ta in {_tokens(a, True), _tokens(a, False)}
               for tb in {_tokens(b, True), _tokens(b, False)})


@functools.lru_cache(maxsize=None)
def overlaps(a: str, b: str) -> bool:
    """두 소유 경로 패턴에 같이 드는 경로가 있을 수 있는가. 판정을 확신할 수 없으면 겹친다고 답한다.
    조각('/' 사이) 단위로 비교하므로 'src/Form.tsx'와 'src/FormShell.tsx', 'docs/a/**'와 'docs/ab/**'는 겹치지 않는다."""
    sa, sb = _segments(a), _segments(b)
    if not sa or not sb:
        return True
    # 리터럴 접두어가 서로 갈리면 같이 맞는 경로가 없다. 대부분의 쌍이 여기서 끝난다
    pa, pb = _prefix("/".join(sa)), _prefix("/".join(sb))
    if not (pa.startswith(pb) or pb.startswith(pa)):
        return False
    # 조각 안에서 '**'가 다른 글자와 붙어 있으면('a**b') 도구마다 뜻이 달라 판정하지 않는다
    if any("**" in s and s != "**" for s in sa + sb):
        return True
    # '**'는 조각 0개 이상을 받는다
    return _meet(_with_subtree(sa), _with_subtree(sb), "**", _seg_overlap)


def _with_subtree(segs: list) -> list:
    """'src/api'처럼 디렉터리를 적은 경로는 그 아래 전부를 갖는다. 마지막 조각이 글자 그대로의 이름이면 파일인지
    디렉터리인지 알 수 없으므로 끝에 '**'를 붙여 본다. 마지막 조각에 '*'나 '?'가 있으면('orders.*', 'Form*')
    glob이 그 층의 이름만 고르고 안으로 내려가지 않으므로 붙이지 않는다."""
    last = segs[-1]
    return segs if "*" in last or "?" in last else segs + ["**"]


def ancestors(data: dict, tid: str) -> set:
    seen, stack = set(), [tid]
    while stack:
        cur = stack.pop()
        t = find(data, cur)
        if not t:
            continue
        for d in t.get("depends_on", []):
            if d not in seen:
                seen.add(d)
                stack.append(d)
    return seen


def concurrent_pairs(data: dict):
    """의존 관계로 순서가 정해지지 않은 task 쌍 = 동시에 돌 수 있는 쌍.
    닫힌 task(done, cancelled)는 더 돌지 않으므로 둘 다 닫히지 않은 쌍만 낸다."""
    ids = [t["id"] for t in data["tasks"] if t["status"] not in CLOSED]
    anc = {i: ancestors(data, i) for i in ids}
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if b in anc[a] or a in anc[b]:
                continue
            yield a, b


# ---------- 명령 ----------

def cmd_init(args):
    p = path_of(args.run)
    if os.path.exists(p):
        sys.exit(f"이미 있다: {p}")
    data = {
        "run": args.run,
        "request": args.request,
        "created": now(),
        "status": "planning",
        "given": [],
        "wanted": [],
        "gaps": [],
        "tasks": [],
        "log": [],
    }
    log(data, "init")
    save(args.run, data)
    for sub in ("reports", "reviews", "critique"):
        os.makedirs(os.path.join(os.path.dirname(p), sub), exist_ok=True)
    notes = os.path.join(os.path.dirname(p), "notes.md")
    if not os.path.exists(notes):
        with open(notes, "w", encoding="utf-8") as f:
            f.write(f"# {args.run} — 결정·질문·가정 기록 (덧붙이기만 한다)\n\n")
    print(f"생성: {p}")


def cmd_add(args):
    data = load(args.run)
    if find(data, args.id):
        sys.exit(f"중복 id: {args.id}")
    if args.agent not in AGENTS:
        sys.exit(f"agent는 {', '.join(AGENTS)} 중 하나")
    target = args.target
    fixes = [s for s in (args.fixes or "").split(",") if s]
    if target:
        tt = task_of(data, target)
        is_judge = args.agent in JUDGES or (args.agent == "security" and not fixes)
        if is_judge:
            # 취소된 판정은 돌지 않은 것이라 횟수에 넣지 않는다
            prev = [t["id"] for t in data["tasks"] if t.get("target") == target and t["agent"] == args.agent and t["status"] != "cancelled"]
            if len(prev) >= 2:
                sys.exit(f"판정은 대상마다 최대 두 번이다: {target}에 {args.agent} task {', '.join(prev)}가 이미 있다. "
                         "남은 지적은 리더가 같은 에이전트에게 되돌려 보내고 산출물을 직접 대조해 닫는다")
        if fixes:
            if args.agent != tt["agent"]:
                sys.exit(f"재작업은 대상 task와 같은 에이전트가 한다: {target}는 {tt['agent']}")
            known = {f["id"]: f for f in tt["findings"]}
            missing = [f for f in fixes if f not in known]
            if missing:
                sys.exit(f"{target}에 없는 finding: {', '.join(missing)}")
            low = [f for f in fixes if severity_of(known[f]) not in FIX_SEVERITIES]
            if low:
                sys.exit(f"blocker·critical·major만 재작업 사유다: {', '.join(low)}. minor는 run 보고서 '알려진 문제'로, trivial은 문서 정합에서 몰아 고치거나 버린다")
    elif fixes:
        sys.exit("--fixes는 --target과 함께 쓴다")
    depends = [s for s in (args.depends or "").split(",") if s]
    if target and target not in depends:
        depends.append(target)
    same = [t for t in data["tasks"] if t.get("target") == target and t["agent"] == args.agent and t["status"] != "cancelled"] if target else []
    rnd = len(same) + 1 if target else 0
    t = {
        "id": args.id,
        "title": args.title,
        "agent": args.agent,
        "paths": [s for s in args.paths.split(",") if s],
        "depends_on": depends,
        "acceptance": args.accept or [],
        "status": "pending",
        "round": rnd,
        "attempts": 0,
        "findings": [],
        "report": f"_tasks/{args.run}/reports/{args.id}.md",
    }
    if target:
        t["target"] = target
    if fixes:
        t["fixes"] = fixes
    for k in OVERRIDES:
        if getattr(args, k):
            t[k] = getattr(args, k)
    data["tasks"].append(t)
    log(data, f"add {args.id} ({args.agent}" + (f" → {target}" if target else "") + ")", args.because)
    save(args.run, data)
    print(f"추가: {args.id} [{args.agent}]" + (f" target={target} round={rnd}" if target else ""))


EDIT_FLAGS = {"title": "--title", "paths": "--paths", "acceptance": "--accept", "depends_on": "--depends", "agent": "--agent"}


def cmd_edit(args):
    data = load(args.run)
    t = task_of(data, args.id)
    if t["status"] in CLOSED:
        sys.exit(f"닫힌 task는 고치지 않는다: {args.id}는 {t['status']}. 바꿀 일이 남았으면 새 task로 등록한다")
    changes = {}
    if args.title is not None:
        changes["title"] = args.title
    if args.paths is not None:
        changes["paths"] = [s for s in args.paths.split(",") if s]
    if args.accept is not None:
        changes["acceptance"] = args.accept
    if args.depends is not None:
        depends = [s for s in args.depends.split(",") if s]
        # add와 같이 대상 task는 늘 의존에 둔다
        if t.get("target") and t["target"] not in depends:
            depends.append(t["target"])
        changes["depends_on"] = depends
    if args.agent is not None:
        changes["agent"] = args.agent
    changes = {k: v for k, v in changes.items() if t.get(k) != v}
    if not changes:
        sys.exit("바뀌는 것이 없다. --title, --paths, --accept, --depends, --agent 중 지금 값과 다른 것을 준다")
    if t["status"] == "running":
        # 에이전트가 이미 브리프를 받아 돌고 있다. 소유 경로를 넓히는 것 말고는 그 브리프와 어긋나게 된다
        locked = [EDIT_FLAGS[k] for k in ("acceptance", "depends_on", "agent") if k in changes]
        if locked:
            sys.exit(f"running인 task는 {', '.join(locked)}를 고칠 수 없다(--title, --paths만). "
                     "다시 계획하려면 set pending --because로 되돌린 뒤 고친다")
    if "agent" in changes:
        if args.agent not in AGENTS:
            sys.exit(f"agent는 {', '.join(AGENTS)} 중 하나")
        if t.get("target"):
            sys.exit(f"대상이 있는 task(판정·재작업)는 에이전트를 바꾸지 않는다. round와 판정 횟수를 에이전트별로 세기 때문이다. "
                     f"{args.id}를 cancel하고 다시 add한다")
        rework = [x["id"] for x in data["tasks"] if x.get("target") == args.id and x.get("fixes") and x["status"] not in CLOSED]
        if rework:
            sys.exit(f"재작업은 대상 task와 같은 에이전트가 한다: {', '.join(rework)}가 {args.id}의 재작업이다. 그것을 먼저 닫거나 cancel한다")
    # 고치기 전부터 있던 오류는 이 수정의 탓이 아니다. 고친 뒤에 새로 생긴 오류만 본다
    before = set(validate(data))
    old = {k: t.get(k) for k in changes}
    t.update(changes)
    errs = [e for e in validate(data) if e not in before]
    if errs:
        print("\n".join("✗ " + e for e in errs))
        sys.exit("고친 원장이 유효하지 않아 반영하지 않았다")

    def shown(v):
        return ", ".join(v) if isinstance(v, list) else str(v)

    # log 항목은 다른 것들처럼 task 번호로 시작한다
    log(data, f"{args.id} edit: " + "; ".join(f"{k} [{shown(old[k])}] → [{shown(changes[k])}]" for k in changes), args.because)
    if "depends_on" in changes and t["status"] == "ready":
        # ready는 지금 던질 수 있다는 뜻이다. 새 의존이 아직 done이 아니면 pending으로 되돌린다
        done = {x["id"] for x in data["tasks"] if x["status"] == "done"}
        if not all(d in done for d in t["depends_on"]):
            t["status"] = "pending"
            log(data, f"{args.id} ready→pending: 의존이 바뀌어 다시 기다린다")
    save(args.run, data)
    for k in changes:
        print(f"{args.id} {k}: [{shown(old[k])}] → [{shown(changes[k])}]")
    if t["status"] == "running":
        print("! running인 task다. 바뀐 내용은 일하는 에이전트에게 따로 알린다")


def cmd_cancel(args):
    data = load(args.run)
    t = task_of(data, args.id)
    cur = t["status"]
    if cur in CLOSED:
        sys.exit(f"이미 닫힌 task다: {args.id}는 {cur}")
    held = [x["id"] for x in data["tasks"] if x["id"] != args.id and x["status"] not in CLOSED
            and (args.id in x.get("depends_on", []) or x.get("target") == args.id)]
    if held:
        sys.exit(f"닫히지 않은 task가 {args.id}에 걸려 있어 취소할 수 없다: {', '.join(held)}  "
                 f"(먼저 edit --depends로 의존을 떼거나 그 task들도 cancel한다. {args.id}를 target으로 삼은 task는 cancel한다)")
    t["status"] = "cancelled"
    log(data, f"{args.id} {cur}→cancelled", args.because)
    settle_run(data)
    save(args.run, data)
    print(f"{args.id}: {cur} → cancelled")
    if cur == "running":
        print("! running이던 task다. 일하던 에이전트는 따로 멈춘다")


def settle_run(data: dict) -> None:
    """닫히지 않은 task가 없으면 run을 done으로 옮긴다. 전부 취소돼 done인 task가 하나도 없으면 끝난 run이 아니므로 그대로 둔다.
    done이던 run에 닫히지 않은 task가 다시 생겼으면 approved로 되돌린다."""
    if all(x["status"] in CLOSED for x in data["tasks"]):
        if data["status"] != "done" and any(x["status"] == "done" for x in data["tasks"]):
            data["status"] = "done"
            log(data, "run done")
    elif data["status"] == "done":
        data["status"] = "approved"


def is_judge_task(t: dict) -> bool:
    """산출물을 고치지 않고 판정만 하는 task인가. security는 대상이 있고 고칠 finding이 없을 때가 검토다."""
    return t["agent"] in JUDGES or (t["agent"] == "security" and bool(t.get("target")) and not t.get("fixes"))


def validate(data: dict) -> list:
    errs = []
    ids = {t["id"] for t in data["tasks"]}
    status = {t["id"]: t["status"] for t in data["tasks"]}
    for t in data["tasks"]:
        if t["status"] not in STATUSES:
            errs.append(f"{t['id']}: 알 수 없는 상태 {t['status']}")
        if t.get("agent") not in AGENTS:
            errs.append(f"{t['id']}: 알 수 없는 에이전트 {t.get('agent')}")
        if not t.get("paths"):
            errs.append(f"{t['id']}: 소유 경로가 없다")
        if not t.get("acceptance"):
            errs.append(f"{t['id']}: 완료 기준(acceptance)이 없다")
        if t.get("agent") in JUDGES - {"critic"} and not t.get("target"):
            errs.append(f"{t['id']}: 리뷰 task는 --target이 있어야 한다")
        if t.get("target") and t["target"] not in ids:
            errs.append(f"{t['id']}: 없는 대상 {t['target']}")
        if t.get("target") and t["target"] not in t.get("depends_on", []):
            errs.append(f"{t['id']}: 대상 {t['target']}에 의존해야 한다")
        for d in t.get("depends_on", []):
            if d not in ids:
                errs.append(f"{t['id']}: 없는 의존 {d}")
            if d == t["id"]:
                errs.append(f"{t['id']}: 자기 의존")
            # 취소된 task는 산출물을 내지 않는다. 거기에 의존하는 task는 영영 ready가 되지 않는다
            if status.get(d) == "cancelled" and t["status"] not in CLOSED:
                errs.append(f"{t['id']}: 취소된 task {d}에 의존한다 — edit --depends로 떼거나 이 task도 cancel하라")
    state = {}

    def dfs(tid):
        state[tid] = 1
        for d in task_of(data, tid).get("depends_on", []):
            if d not in ids:
                continue
            if state.get(d) == 1:
                errs.append(f"의존 사이클: {tid} ↔ {d}")
            elif state.get(d) is None:
                dfs(d)
        state[tid] = 2

    for tid in ids:
        if state.get(tid) is None:
            dfs(tid)
    for a, b in concurrent_pairs(data):
        ta, tb = task_of(data, a), task_of(data, b)
        for pa in ta["paths"]:
            for pb in tb["paths"]:
                if overlaps(pa, pb):
                    errs.append(f"경로 겹침: {a}({pa}) ↔ {b}({pb}) — 의존을 걸거나 경로를 가르라")
    return errs


def cmd_validate(args):
    data = load(args.run)
    errs = validate(data)
    if errs:
        print("\n".join("✗ " + e for e in errs))
        sys.exit(1)
    print("✓ 원장 유효")


def cmd_ready(args):
    data = load(args.run)
    planning = data["status"] == "planning"
    done = {t["id"] for t in data["tasks"] if t["status"] == "done"}
    out = []
    for t in data["tasks"]:
        if planning and t["agent"] not in PLANNING_AGENTS:
            continue
        if t["status"] in ("pending", "ready") and all(d in done for d in t.get("depends_on", [])):
            if t["status"] == "pending":
                t["status"] = "ready"
                log(data, f"{t['id']} pending→ready")
            out.append(t)
    save(args.run, data)
    if not out:
        remaining = [t["id"] for t in data["tasks"] if t["status"] not in CLOSED]
        hint = " (승인 전: 조사·구조·보안 요건·명세·비평·문서 리뷰 외는 approve 뒤에)" if planning else ""
        print("투입 가능한 task 없음." + (f" 미완료: {', '.join(remaining)}" if remaining else " 전부 닫힘.") + hint)
        return
    for t in out:
        extra = f"\ttarget={t['target']} r{t['round']}" if t.get("target") else ""
        print(f"{t['id']}\t{t['agent']}\t{t['title']}{extra}")


def cmd_set(args):
    data = load(args.run)
    t = task_of(data, args.id)
    cur, new = t["status"], args.status
    deferred = ""
    if new not in STATUSES:
        sys.exit(f"알 수 없는 상태: {new}")
    if new == "cancelled":
        sys.exit(f"취소는 cancel 명령으로 한다: ledger.py cancel {args.run} {args.id} --because \"이유\"")
    if new not in TRANSITIONS[cur]:
        sys.exit(f"허용되지 않는 전이: {cur} → {new}")
    if new == "pending" and cur in ("running", "failed") and not args.because:
        sys.exit(f"{cur} → pending은 다시 계획하려고 되돌리는 것이다. --because로 이유를 적는다")
    if args.agent_id and new != "running":
        sys.exit("--agent-id는 running으로 옮길 때만 쓴다")
    if new == "running":
        t["attempts"] += 1
        # 지금 이 task를 맡은 서브에이전트의 id. 주지 않으면 앞서 적힌 것을 지운다. 새 인스턴스로 다시 던졌는데
        # 옛 id가 남아 있으면 진행 점검이 엉뚱한 에이전트를 보기 때문이다
        if args.agent_id:
            t["agent_id"] = args.agent_id
        else:
            t.pop("agent_id", None)
    for k in OVERRIDES:
        v = getattr(args, k)
        if v == "default":
            t.pop(k, None)
        elif v:
            t[k] = v
    if new == "done" and t.get("fixes") and t.get("target"):
        tt = task_of(data, t["target"])
        still = [f["id"] for f in tt["findings"] if f["id"] in t["fixes"] and f["status"] == "open"]
        # 해소를 확인하는 것은 2차 판정인데, 그 판정 task는 이 재작업이 done이어야 ready가 된다. 서로를 기다리지 않게,
        # 같은 대상의 2차 판정이 닫히지 않은 채 원장에 있으면 open인 채로 done을 받고 확인을 그 판정에 맡긴다
        second = [x["id"] for x in data["tasks"] if is_judge_task(x) and x.get("target") == t["target"]
                  and x.get("round", 0) >= 2 and x["status"] not in CLOSED]
        if still and not second:
            sys.exit(f"고치기로 한 finding이 아직 open이라 done 불가: {', '.join(still)}  "
                     f"(finding resolve 또는 waive 먼저. 2차 판정이 확인할 것이면 그 판정 task를 먼저 add한다)")
        if still:
            deferred = f" [open finding {', '.join(still)}의 해소 확인은 {', '.join(second)}]"
            print(f"! {', '.join(still)}는 open인 채로 둔다. 해소 확인은 2차 판정 {', '.join(second)}가 한다")
    if new == "done" and cur != "failed":
        docs_gate(t, getattr(args, "skip_docs_check", False), args.because)
    t["status"] = new
    log(data, f"{args.id} {cur}→{new}" + (f": {args.note}" if args.note else "") + (" [docs 검사 건너뜀]" if getattr(args, "skip_docs_check", False) else "") + deferred, args.because)
    settle_run(data)
    save(args.run, data)
    print(f"{args.id}: {cur} → {new}")


def docs_gate(t: dict, skip: bool, because: str | None) -> None:
    """문서 task가 done이 되려면 docs/ 경계 검사를 통과해야 한다."""
    is_judge = t["agent"] in JUDGES or (t["agent"] == "security" and t.get("target") and not t.get("fixes"))
    doc_paths = [p for p in t["paths"] if p.startswith("docs/")]
    if is_judge or not doc_paths:
        return
    if skip:
        if not because:
            sys.exit("--skip-docs-check는 --because와 함께만 쓴다")
        print("! docs 경계 검사 건너뜀 (log에 기록)")
        return
    if not os.path.exists(DOCS_LINT):
        print(f"! docs-lint.py가 없어 경계 검사를 건너뜀: {DOCS_LINT}")
        return
    wt = os.path.join(ROOT, ".worktrees", (t.get("target") or t["id"]).lower())
    base = wt if os.path.isdir(wt) else ROOT
    import glob as _glob
    files = []
    for p in doc_paths:
        files += [f for f in _glob.glob(os.path.join(base, p), recursive=True) if f.endswith(".md") and os.path.isfile(f)]
    if not files:
        return
    import subprocess
    env = dict(os.environ, ORCHESTRATION_ROOT=base)
    r = subprocess.run([sys.executable, DOCS_LINT, "docs", *files], env=env, capture_output=True, text=True)
    sys.stdout.write(r.stdout)
    if r.returncode != 0:
        sys.exit(f"{t['id']}: docs/ 경계 위반이 있어 done 불가. 위 출력을 만든 에이전트({t['agent']})에게 그대로 넘겨 지우게 한다. 판정 task가 아니다")


def cmd_finding(args):
    data = load(args.run)
    t = task_of(data, args.id)
    if args.op == "add":
        if args.severity:
            args.severity = args.severity.lower()
        if args.severity not in SEVERITIES:
            sys.exit(f"심각도는 {SEVERITIES} 중 하나(기준은 verify-loop 스킬의 표)")
        if any(f["id"] == args.fid for f in t["findings"]):
            sys.exit(f"중복 finding: {args.fid}")
        t["findings"].append({
            "id": args.fid, "severity": args.severity, "text": args.text or "",
            "status": "open",
        })
        log(data, f"{args.id} finding {args.fid} ({args.severity})")
    else:
        for f in t["findings"]:
            if f["id"] == args.fid:
                f["status"] = "resolved" if args.op == "resolve" else "waived"
                if args.note:
                    f["note"] = args.note
                log(data, f"{args.id} {args.fid} {f['status']}")
                break
        else:
            sys.exit(f"finding 없음: {args.fid}")
    save(args.run, data)
    print("ok")


def cmd_brief(args):
    """브리프에 옮길 것만 뽑는다. 리더가 원장을 손으로 뒤지지 않게."""
    data = load(args.run)
    t = task_of(data, args.id)
    out = {k: t[k] for k in ("id", "agent", "title", "paths", "acceptance", "round") if k in t}
    for k in ("target", "fixes", *OVERRIDES):
        if k in t:
            out[k] = t[k]
    out["depends"] = [
        {"id": d, "title": task_of(data, d)["title"], "paths": task_of(data, d)["paths"], "report": task_of(data, d)["report"]}
        for d in t.get("depends_on", [])
    ]
    if t.get("target"):
        tt = task_of(data, t["target"])
        out["target_task"] = {"agent": tt["agent"], "paths": tt["paths"], "report": tt["report"],
                              "open_findings": [f for f in tt["findings"] if f["status"] == "open"]}
    out["worktree"] = f".worktrees/{(t.get('target') or t['id']).lower()}"
    print(json.dumps(out, ensure_ascii=False, indent=2))


def cmd_approve(args):
    data = load(args.run)
    errs = validate(data)
    if errs:
        print("\n".join("✗ " + e for e in errs))
        sys.exit("유효하지 않은 원장은 승인할 수 없다")
    if not data["tasks"]:
        sys.exit("task가 없다")
    data["status"] = "approved"
    log(data, "approved")
    save(args.run, data)
    print("승인 기록됨")


def cmd_show(args):
    data = load(args.run)
    print(f"run: {data['run']}  status: {data['status']}  request: {data['request']}")
    if data.get("gaps"):
        print("gaps:")
        for g in data["gaps"]:
            print(f"  {g.get('id','?')} [{g.get('kind','?')}] {g.get('item','')} → {g.get('resolution','미결')}")
    print(f"{'id':<8}{'status':<10}{'agent':<19}{'target':<10}{'deps':<14}{'findings':<12}title")
    for t in data["tasks"]:
        open_f = sum(1 for f in t["findings"] if f["status"] == "open")
        fs = f"{open_f} open/{len(t['findings'])}" if t["findings"] else "-"
        tg = f"{t['target']} r{t['round']}" if t.get("target") else "-"
        print(f"{t['id']:<8}{t['status']:<10}{t['agent']:<19}{tg:<10}{','.join(t['depends_on']) or '-':<14}{fs:<12}{t['title']}" + "".join(f"  [{k}: {t[k]}]" for k in OVERRIDES if t.get(k)))
        if args.paths:
            for p in t["paths"]:
                print(f"{'':<8}  paths: {p}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)

    p = sp.add_parser("init"); p.add_argument("run"); p.add_argument("--request", required=True); p.set_defaults(fn=cmd_init)
    p = sp.add_parser("add"); p.add_argument("run"); p.add_argument("id"); p.add_argument("--agent", required=True)
    p.add_argument("--title", required=True); p.add_argument("--paths", required=True); p.add_argument("--depends")
    p.add_argument("--accept", action="append"); p.add_argument("--because")
    p.add_argument("--target"); p.add_argument("--fixes"); p.add_argument("--model"); p.add_argument("--effort", choices=EFFORTS); p.set_defaults(fn=cmd_add)
    p = sp.add_parser("edit", help="등록한 task의 제목·경로·완료 기준·의존·에이전트를 고친다")
    p.add_argument("run"); p.add_argument("id")
    p.add_argument("--title"); p.add_argument("--paths", help="쉼표로 가른 소유 경로. 통째로 바뀐다. running에도 허용")
    p.add_argument("--accept", action="append", help="완료 기준. 여러 번 줄 수 있고, 준 것으로 통째로 바뀐다. running이면 거부")
    p.add_argument("--depends", help="쉼표로 가른 의존 task. 통째로 바뀐다(\"\"는 비움). running이면 거부")
    p.add_argument("--agent", help="맡을 에이전트. running이면 거부")
    p.add_argument("--because", required=True, help="고치는 이유. log에 바뀐 내용과 함께 남는다"); p.set_defaults(fn=cmd_edit)
    p = sp.add_parser("cancel", help="task를 cancelled로 닫는다. 닫히지 않은 task가 걸려 있으면 거부")
    p.add_argument("run"); p.add_argument("id"); p.add_argument("--because", required=True, help="취소하는 이유"); p.set_defaults(fn=cmd_cancel)
    p = sp.add_parser("validate"); p.add_argument("run"); p.set_defaults(fn=cmd_validate)
    p = sp.add_parser("ready"); p.add_argument("run"); p.set_defaults(fn=cmd_ready)
    p = sp.add_parser("set"); p.add_argument("run"); p.add_argument("id"); p.add_argument("status"); p.add_argument("--note"); p.add_argument("--because"); p.add_argument("--skip-docs-check", action="store_true"); p.add_argument("--model"); p.add_argument("--effort", choices=EFFORTS + ["default"])
    p.add_argument("--agent-id", help="running으로 옮길 때 던진 서브에이전트의 id. agent-check.py가 에이전트와 task를 잇는 데 쓴다"); p.set_defaults(fn=cmd_set)
    p = sp.add_parser("finding"); p.add_argument("run"); p.add_argument("id"); p.add_argument("op", choices=["add", "resolve", "waive"])
    p.add_argument("fid"); p.add_argument("severity", nargs="?"); p.add_argument("text", nargs="?"); p.add_argument("--note"); p.set_defaults(fn=cmd_finding)
    p = sp.add_parser("brief"); p.add_argument("run"); p.add_argument("id"); p.set_defaults(fn=cmd_brief)
    p = sp.add_parser("approve"); p.add_argument("run"); p.set_defaults(fn=cmd_approve)
    p = sp.add_parser("show"); p.add_argument("run"); p.add_argument("--paths", action="store_true"); p.set_defaults(fn=cmd_show)

    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
