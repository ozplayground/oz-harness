#!/usr/bin/env python3
"""하네스 실행 기록 감사. 표준 라이브러리만 사용한다.

run이 남긴 기록(원장, 리더 메모, 서브에이전트 기록)에서 하네스의 버그와 비효율을 가리키는
신호를 뽑는다. 이 스크립트는 "어디를 봐야 하는가"까지만 낸다. 원인 판단과 수정안은
harness-improver가 신호가 가리키는 원본을 직접 읽고 낸다.

사용법:
  harness-audit.py record                  # SubagentStop hook이 부른다. 표준 입력의 hook JSON을 읽어
                                           # _tasks/_harness/agent-runs.jsonl에 요약 한 줄을 덧붙인다
  harness-audit.py run <run> [--scan] [--projects-dir DIR]
                                           # 감사 보고를 _tasks/_harness/audits/<run>.md와 .json에 쓴다
                                           # --scan: hook 요약이 없는 에이전트를 세션 기록 폴더에서 찾아 읽는다
  harness-audit.py lint                    # 에이전트·스킬 정의의 기계 검사. 문제가 있으면 종료 코드 1
  harness-audit.py trend                   # 지금까지의 감사(.json)에서 주요 지표를 run별로 나란히 보여 준다

서브에이전트 기록(~/.claude/projects/…/subagents/agent-<id>.jsonl)의 형식은 Claude Code 버전에 따라
바뀔 수 있다. 그래서 끝날 때마다 hook으로 요약을 남겨 두고, 읽을 때는 없는 필드를 0으로 본다.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or HERE.parents[3])
HARNESS_DIR = ROOT / "_tasks" / "_harness"
RUNS_LOG = HARNESS_DIR / "agent-runs.jsonl"

# 신호의 임계값. 넘으면 보고에 표시한다. 프로젝트의 규모와 성격에 맞춰 고쳐 쓴다.
LIMITS = {
    "reinject_rate": 0.10,        # 에이전트 종류별 attempts 2 이상인 task 비율
    "rework_after_judge": 0.70,   # 판정받은 대상 가운데 재작업으로 간 비율
    "major_share": 0.60,          # finding 가운데 major 비율
    "waived_share": 0.10,         # finding 가운데 기각 비율
    "override_rate": 0.30,        # 에이전트 종류별 model·effort를 바꿔 던진 task 비율
    "done_without_because": 0.05, # 근거 없이 done으로 옮긴 비율
    "stuck_hours": 12,            # running에 머문 시간
    "tool_error_rate": 0.02,      # 도구 호출 가운데 오류 비율
    "same_error": 10,             # 같은 오류 메시지 건수
    "rejects_per_agent": 2,       # 한 에이전트가 받은 권한 거부
    "loop_len": 3,                # 같은 Bash 명령 연속 실행
    "sleeps_per_agent": 20,       # 한 에이전트의 sleep·대기 명령 수
    "max_context": 400_000,       # 한 턴의 입력 토큰(캐시 포함)
    "first_context": 60_000,      # 첫 턴의 입력 토큰. 사전 로드한 스킬과 브리프의 크기다
    "instructions": 4,            # 한 인스턴스가 받은 지시 수
    "judge_rework_tokens": 0.35,  # 전체 토큰 가운데 판정과 재작업의 비율
    "skill_lines": 500,           # SKILL.md 본문 줄 수
}
JUDGES = {"critic", "doc-reviewer", "code-reviewer", "security"}
CLOSED = {"done", "cancelled"}
FIX_SEVERITIES = {"blocker", "critical", "major"}
# 기록 파일에서 용량의 대부분을 차지하고 감사에는 쓰지 않는 줄. json으로 풀기 전에 건너뛴다
SKIP_PREFIX = ('{"type":"api-request', '{"type":"data-flow-records"', '{"type":"file-history')
RELAY = ("The coordinator sent a message while you were working:",
         "Another Claude session sent a message while you were working:")
TASK_RE = re.compile(r"\btask:?\s+([A-Z][A-Za-z0-9-]*)")
SLEEP_RE = re.compile(r"(^|[;&|]\s*)sleep \d|until .*;\s*do|while .*sleep")
# 리더 메모에서 하네스 자체를 가리킬 가능성이 큰 줄. 사람이 읽을 목록을 만들 뿐 판단하지 않는다
NOTE_RE = re.compile(r"하네스|스킬|지침|git-workflow|ledger|원장에 .{0,12}(없|못)|권한 검사|거부|우회|리더 실수|정정|소유 (경로 )?밖"
                     r"|디스크|한도|즉석|규칙이 없")


def parse_ts(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
    except (ValueError, AttributeError):
        return None


def text_of(content) -> str:
    if isinstance(content, str):
        return content
    parts = []
    for item in content or []:
        if isinstance(item, dict):
            value = item.get("text") if item.get("type") == "text" else item.get("content")
            if isinstance(value, str):
                parts.append(value)
    return "\n".join(parts)


def normalize_error(text: str) -> str:
    """오류 메시지에서 경로·해시·숫자를 지워 같은 종류끼리 세어지게 한다."""
    text = re.sub(r"</?tool_use_error>", "", text).strip()
    # "Exit code 1"만 있는 첫 줄은 종류를 가르지 못한다. 그 다음 줄을 본다
    lines = [line for line in text.splitlines() if line.strip() and not re.fullmatch(r"(Error: )?Exit code \d+", line.strip())]
    if not lines:
        return "종료 코드만 있고 출력 없음"
    pick = next((line for line in lines if re.search(
        r"[Ee]rror|fatal|No such|not found|denied|failed|FAILED|panic|cannot|Traceback|exceeds|Blocked|거부|실패", line)),
        lines[0] if lines else "")
    pick = re.sub(r"/[\w./@+-]{6,}", "<경로>", pick)
    pick = re.sub(r"\b[0-9a-f]{7,}\b", "<해시>", pick)
    return re.sub(r"\d+", "N", pick).strip()[:100]


def summarize(path: Path) -> dict:
    """서브에이전트 기록 하나를 한 줄 요약으로 만든다."""
    out = {"turns": 0, "tokens": {"in": 0, "cache_write": 0, "cache_read": 0, "out": 0}, "max_context": 0,
           "first_context": 0, "tools": 0, "tool_errors": 0, "errors": {}, "rejects": [], "loop": 0, "loop_cmd": "",
           "sleeps": 0, "instructions": 0, "skills": [], "reported": False, "api_errors": 0, "compactions": 0,
           "tasks": [], "first": None, "last": None, "model": None, "effort": None, "brief_head": ""}
    errors: Counter = Counter()
    seen_ids, pending = set(), {}
    last_kind, prev_cmd, streak = None, None, 0
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if line.startswith(SKIP_PREFIX):
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            kind = entry.get("type")
            stamp = entry.get("timestamp")
            if stamp and kind in ("user", "assistant", "system"):
                out["first"] = out["first"] or stamp
                out["last"] = stamp
            if kind == "system":
                if entry.get("subtype") == "compact_boundary":
                    out["compactions"] += 1
                continue
            if kind == "attachment":
                att = entry.get("attachment") or {}
                if att.get("type") == "invoked_skills":
                    out["skills"] += [s.get("name") for s in att.get("skills", []) if s.get("name")]
                continue
            message = entry.get("message") or {}
            content = message.get("content")
            if kind == "assistant":
                if entry.get("isApiErrorMessage"):
                    out["api_errors"] += 1
                    last_kind = "api_error"
                    continue
                # 같은 응답이 내용 조각마다 한 줄씩 반복해 적힌다. 응답 번호로 한 번만 센다
                mid = message.get("id")
                if mid and mid not in seen_ids:
                    seen_ids.add(mid)
                    usage = message.get("usage") or {}
                    tok = {"in": usage.get("input_tokens") or 0, "cache_write": usage.get("cache_creation_input_tokens") or 0,
                           "cache_read": usage.get("cache_read_input_tokens") or 0, "out": usage.get("output_tokens") or 0}
                    for key, value in tok.items():
                        out["tokens"][key] += value
                    context = tok["in"] + tok["cache_write"] + tok["cache_read"]
                    out["max_context"] = max(out["max_context"], context)
                    out["turns"] += 1
                    if out["turns"] == 1:
                        out["first_context"] = context
                    out["model"] = message.get("model") or out["model"]
                    out["effort"] = entry.get("effort") or out["effort"]
                for item in content or []:
                    if not isinstance(item, dict):
                        continue
                    if item.get("type") == "tool_use":
                        name, args = item.get("name"), item.get("input") or {}
                        out["tools"] += 1
                        last_kind = "report" if name == "SubagentHandback" else "tool"
                        command = ""
                        if name == "Bash":
                            command = re.sub(r"\s+", " ", (args.get("command") or "").strip())
                            if SLEEP_RE.search(command):
                                out["sleeps"] += 1
                            streak = streak + 1 if command == prev_cmd else 1
                            prev_cmd = command
                            if streak > out["loop"]:
                                out["loop"], out["loop_cmd"] = streak, command[:120]
                        pending[item.get("id")] = (name, command[:160])
                    elif item.get("type") == "text" and (item.get("text") or "").strip():
                        last_kind = "text"
            elif kind == "user":
                results = [i for i in content or [] if isinstance(i, dict) and i.get("type") == "tool_result"] \
                    if isinstance(content, list) else []
                if results:
                    decision = entry.get("permissionDecision") or {}
                    for item in results:
                        name, command = pending.pop(item.get("tool_use_id"), ("?", ""))
                        if decision.get("decision") == "reject":
                            out["rejects"].append({"tool": name, "cmd": command,
                                                   "reason": decision.get("classifierCategory") or decision.get("reasonCode")})
                        elif item.get("is_error"):
                            out["tool_errors"] += 1
                            errors[f"{name}: {normalize_error(text_of(item.get('content')))}"] += 1
                    continue
                text = text_of(content).strip()
                if entry.get("isMeta") or text.startswith("<"):
                    # 스킬을 로드하면 스킬 이름이 든 안내 메시지가 기록에 남는다
                    found = re.search(r"<command-name>/?([^<]+)</command-name>", text)
                    if found and "<command-message>" in text:
                        out["skills"].append(found.group(1).strip())
                    if not text.startswith(RELAY):
                        continue
                if not text or entry.get("isCompactSummary"):
                    continue
                out["instructions"] += 1
                body = text
                for prefix in RELAY:
                    body = body.removeprefix(prefix).strip()
                if out["instructions"] == 1:
                    out["brief_head"] = body[:200]
                out["tasks"] += TASK_RE.findall(body)[:1]
    out["errors"] = dict(errors.most_common(5))
    out["reported"] = last_kind in ("report", "text")
    out["skills"] = sorted(set(out["skills"]))
    out["tasks"] = list(dict.fromkeys(out["tasks"]))
    first, last = parse_ts(out["first"] or ""), parse_ts(out["last"] or "")
    out["minutes"] = round((last - first).total_seconds() / 60, 1) if first and last else 0
    meta_path = path.with_suffix("").with_suffix(".meta.json")
    meta = {}
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            meta = {}
    out["agent_type"] = meta.get("agentType")
    out["description"] = meta.get("description", "")
    out["fork"] = bool(meta.get("isFork"))
    out["depth"] = meta.get("spawnDepth")
    out["agent_id"] = path.stem.removeprefix("agent-")
    out["transcript"] = str(path)
    return out


def weighted(tokens: dict) -> float:
    """토큰을 비용에 가깝게 한 숫자로 합친다(입력 1, 캐시 쓰기 1.25, 캐시 읽기 0.1, 출력 5). 추정이다."""
    return tokens.get("in", 0) + 1.25 * tokens.get("cache_write", 0) + 0.1 * tokens.get("cache_read", 0) + 5 * tokens.get("out", 0)


# ── record ────────────────────────────────────────────────────────────────

def cmd_record(_args) -> int:
    try:
        event = json.load(sys.stdin)
        path = event.get("agent_transcript_path")
        if not path or not event.get("agent_type") or not Path(path).exists():
            return 0          # 서브에이전트가 아니거나 기록이 아직 없다
        row = summarize(Path(path))
        row["agent_type"] = row["agent_type"] or event.get("agent_type")
        row["agent_id"] = event.get("agent_id") or row["agent_id"]
        row["session"] = event.get("session_id")
        row["recorded"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        HARNESS_DIR.mkdir(parents=True, exist_ok=True)
        with RUNS_LOG.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:         # hook은 어떤 경우에도 일을 막지 않는다
        pass
    return 0


# ── run ───────────────────────────────────────────────────────────────────

def load_agents(scan: bool, since: datetime | None, projects_dir: Path | None = None) -> list[dict]:
    rows: dict[str, dict] = {}
    if RUNS_LOG.exists():
        for line in RUNS_LOG.open(encoding="utf-8"):
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            rows[row.get("agent_id", "")] = row      # 같은 에이전트는 마지막 요약이 가장 길다
    # hook은 마지막 턴이 기록되기 전에 돌 수 있다. 기록이 남아 있으면 다시 읽는다
    for agent_id, row in list(rows.items()):
        path = Path(row.get("transcript", ""))
        if path.exists():
            fresh = summarize(path)
            fresh["agent_type"] = fresh["agent_type"] or row.get("agent_type")
            rows[agent_id] = fresh
    if scan:
        slug = "-" + str(ROOT.resolve()).replace("/", "-").lstrip("-")
        base = projects_dir or Path.home() / ".claude" / "projects" / slug
        for path in base.glob("*/subagents/agent-*.jsonl"):
            agent_id = path.stem.removeprefix("agent-")
            if agent_id in rows or (since and datetime.fromtimestamp(path.stat().st_mtime) < since):
                continue
            rows[agent_id] = summarize(path)
    return list(rows.values())


def expected_skills() -> dict[str, list[str]]:
    out = {}
    for path in (ROOT / ".claude" / "agents").glob("*.md"):
        front = re.match(r"---\n(.*?)\n---", path.read_text(encoding="utf-8"), re.S)
        if not front:
            continue
        block = re.search(r"^skills:\n((?:[ \t]+- .*\n?)+)", front.group(1) + "\n", re.M)
        out[path.stem] = [line.strip()[2:].strip() for line in block.group(1).splitlines()] if block else []
    return out


def task_kind(task: dict) -> str:
    if task.get("fixes"):
        return "재작업"
    if task.get("agent") in JUDGES and task.get("target"):
        return "판정"
    return "산출물"


def percentile(values: list[float], q: float) -> float:
    if not values:
        return 0
    values = sorted(values)
    return values[min(len(values) - 1, int(len(values) * q))]


def audit_ledger(data: dict) -> tuple[dict, list[dict]]:
    tasks, log = data["tasks"], data.get("log", [])
    by_id = {t["id"]: t for t in tasks}
    metrics: dict = {"tasks": len(tasks), "status": dict(Counter(t["status"] for t in tasks)),
                     "kinds": dict(Counter(task_kind(t) for t in tasks))}
    signals: list[dict] = []

    def signal(name, value, limit, flagged, where):
        signals.append({"signal": name, "value": value, "limit": limit, "flagged": bool(flagged), "where": where})

    per_agent = Counter(t["agent"] for t in tasks)
    retried = [t for t in tasks if t.get("attempts", 0) >= 2]
    for agent, count in sorted(Counter(t["agent"] for t in retried).items()):
        rate = count / per_agent[agent]
        signal(f"다시 투입한 비율 — {agent}", f"{count}/{per_agent[agent]} ({rate:.0%})", f"{LIMITS['reinject_rate']:.0%}",
               rate > LIMITS["reinject_rate"] and count >= 2, ", ".join(t["id"] for t in retried if t["agent"] == agent))

    # 로그에서 상태 전이를 task별로 모은다. 형식은 "T2 running→done"
    moves: dict[str, list[tuple[datetime | None, str, str, str]]] = defaultdict(list)
    for row in log:
        found = re.match(r"(\S+) (\w+)→(\w+)", row.get("event", ""))
        if found:
            moves[found.group(1)].append((parse_ts(row.get("at", "")), found.group(2), found.group(3), row.get("because") or ""))
    closing_failed = [tid for tid, rows in moves.items() if any(a == "failed" and b == "done" for _, a, b, _ in rows)]
    signal("failed에서 바로 닫은 task", len(closing_failed), 0, closing_failed,
           ", ".join(closing_failed[:30]) + " — 계획이 바뀐 task는 cancel이나 edit으로 처리한다")
    manual = [row for row in log if re.search(r"manual|직접 수정|손으로", (row.get("event", "") + (row.get("because") or "")))]
    signal("원장을 직접 고친 흔적", len(manual), 0, manual, "; ".join(f"{r.get('at')} {r.get('event')}" for r in manual[:10]))
    edits = [row for row in log if re.match(r"\S+ (edit:|\w+→cancelled)", row.get("event", ""))]
    signal("등록 뒤 고치거나 취소한 task", f"{len(edits)}건", f"task의 {LIMITS['reinject_rate']:.0%}",
           len(edits) >= 3 and len(edits) > LIMITS["reinject_rate"] * len(tasks), "분할이 자주 바뀌면 계획 단계의 입력이 비어 있는 것이다")

    judged = {t["target"] for t in tasks if t.get("agent") in JUDGES and t.get("target")}
    reworked = Counter(t["target"] for t in tasks if t.get("fixes") and t.get("target"))
    if judged:
        rate = len(judged & set(reworked)) / len(judged)
        signal("판정 뒤 재작업으로 간 대상", f"{len(judged & set(reworked))}/{len(judged)} ({rate:.0%})",
               f"{LIMITS['rework_after_judge']:.0%}", rate > LIMITS["rework_after_judge"],
               "판정이 재작업을 거의 매번 만들면 심각도 기준이나 입력 문서의 질을 본다")
    repeat = [f"{target}×{n}" for target, n in reworked.items() if n >= 2]
    signal("재작업이 두 번 이상인 대상", len(repeat), 0, repeat, ", ".join(repeat[:30]))

    findings = [(t["id"], f) for t in tasks for f in t.get("findings", [])]
    severity = Counter(f.get("severity") for _, f in findings)
    metrics["findings"] = {"total": len(findings), "severity": dict(severity),
                           "status": dict(Counter(f.get("status") for _, f in findings))}
    if findings:
        share = severity.get("major", 0) / len(findings)
        signal("finding 가운데 major", f"{severity.get('major', 0)}/{len(findings)} ({share:.0%})", f"{LIMITS['major_share']:.0%}",
               share > LIMITS["major_share"] and len(findings) >= 20, "major가 대부분이면 심각도 표가 가려 주지 못하는 것이다")
        waived = [f"{tid}:{f.get('id')}" for tid, f in findings if f.get("status") == "waived"]
        signal("기각한 finding", f"{len(waived)}/{len(findings)}", f"{LIMITS['waived_share']:.0%}",
               len(waived) / len(findings) > LIMITS["waived_share"], ", ".join(waived[:20]))
        # 재작업을 닫고 2차 판정을 기다리는 동안에는 지적이 열려 있는 것이 정상이다
        awaiting = {t.get("target") for t in tasks if t.get("agent") in JUDGES and t.get("target") and t["status"] not in CLOSED}
        still_open = [f"{tid}:{f.get('id')}" for tid, f in findings
                      if f.get("status") == "open" and f.get("severity") in FIX_SEVERITIES
                      and by_id[tid]["status"] in CLOSED and tid not in awaiting]
        signal("닫힌 task에 열린 채 남은 blocker·critical·major", len(still_open), 0, still_open, ", ".join(still_open[:30]))

    overridden = Counter(t["agent"] for t in tasks if t.get("model") or t.get("effort"))
    for agent, count in sorted(overridden.items()):
        rate = count / per_agent[agent]
        signal(f"모델·effort를 바꿔 던진 비율 — {agent}", f"{count}/{per_agent[agent]} ({rate:.0%})", f"{LIMITS['override_rate']:.0%}",
               rate > LIMITS["override_rate"] and count >= 3, "대부분을 바꿔 던지면 정의의 기본값이나 dispatch 표가 이 프로젝트와 안 맞는다")

    done_moves = [(tid, when, because) for tid, rows in moves.items() for when, a, b, because in rows if a == "running" and b == "done"]
    if done_moves:
        bare = [tid for tid, _, because in done_moves if not because.strip()]
        signal("근거 없이 done으로 옮긴 것", f"{len(bare)}/{len(done_moves)}", f"{LIMITS['done_without_because']:.0%}",
               len(bare) / len(done_moves) > LIMITS["done_without_because"], ", ".join(bare[:30]))
    skipped = [row for row in log if "docs 검사 건너뜀" in (row.get("because") or "") + row.get("event", "")]
    signal("docs 경계 검사를 건너뛴 것", len(skipped), 0, skipped, "; ".join(f"{r.get('at')} {r.get('event')}" for r in skipped[:10]))

    # running에 머문 시간. 마지막 running 진입부터 그 다음 전이까지
    durations: dict[str, list[float]] = defaultdict(list)
    stuck = []
    for tid, rows in moves.items():
        started = None
        for when, a, b, _ in rows:
            if b == "running":
                started = when
            elif a == "running" and started and when:
                minutes = (when - started).total_seconds() / 60
                if tid in by_id:
                    durations[by_id[tid]["agent"]].append(minutes)
                if minutes > LIMITS["stuck_hours"] * 60:
                    stuck.append(f"{tid}({minutes / 60:.0f}h)")
                started = None
    metrics["minutes_by_agent"] = {agent: {"n": len(v), "median": round(statistics.median(v), 1), "p90": round(percentile(v, 0.9), 1)}
                                   for agent, v in sorted(durations.items())}
    signal(f"running에 {LIMITS['stuck_hours']}시간 넘게 머문 task", len(stuck), 0, stuck,
           ", ".join(stuck[:20]) + " — 멈춘 동안 running으로 둔 것이면 소요 시간 통계에서 뺀다")
    return metrics, signals


def audit_agents(agents: list[dict], data: dict) -> tuple[dict, list[dict]]:
    by_id = {t["id"]: t for t in data["tasks"]}
    signals: list[dict] = []

    def signal(name, value, limit, flagged, where):
        signals.append({"signal": name, "value": value, "limit": limit, "flagged": bool(flagged), "where": where})

    def label(agent: dict) -> str:
        return f"{agent.get('agent_type')}:{','.join(agent.get('tasks') or []) or agent.get('description', '')[:20]}({agent.get('agent_id', '')[:7]})"

    total = sum(weighted(a["tokens"]) for a in agents) or 1
    by_type: dict[str, dict] = defaultdict(lambda: {"n": 0, "weighted": 0.0, "minutes": [], "first_context": []})
    by_kind: Counter = Counter()
    for agent in agents:
        kind = "fork" if agent.get("fork") else (agent.get("agent_type") or "?")
        row = by_type[kind]
        row["n"] += 1
        row["weighted"] += weighted(agent["tokens"])
        row["minutes"].append(agent.get("minutes", 0))
        row["first_context"].append(agent.get("first_context", 0))
        task = next((by_id[t] for t in agent.get("tasks", []) if t in by_id), None)
        by_kind[task_kind(task) if task else ("조사" if agent.get("agent_type") == "investigator" else "기타")] += weighted(agent["tokens"])
    metrics = {"agents": len(agents), "weighted_tokens": round(total),
               "by_type": {k: {"n": v["n"], "share": round(v["weighted"] / total, 3), "median_minutes": round(statistics.median(v["minutes"]), 1),
                               "median_first_context": round(statistics.median(v["first_context"]))} for k, v in sorted(by_type.items())},
               "by_kind": {k: round(v / total, 3) for k, v in by_kind.most_common()}}
    judge_share = (by_kind.get("판정", 0) + by_kind.get("재작업", 0)) / total
    signal("토큰 가운데 판정과 재작업", f"{judge_share:.0%}", f"{LIMITS['judge_rework_tokens']:.0%}",
           judge_share > LIMITS["judge_rework_tokens"], "판정을 묶거나 심각도 기준을 본다")

    calls = sum(a.get("tools", 0) for a in agents)
    errors = sum(a.get("tool_errors", 0) for a in agents)
    top: Counter = Counter()
    for agent in agents:
        top.update(agent.get("errors", {}))
    metrics["tool_calls"], metrics["tool_errors"] = calls, errors
    metrics["top_errors"] = dict(top.most_common(10))
    signal("도구 오류 비율", f"{errors}/{calls} ({errors / calls:.1%})" if calls else "0", f"{LIMITS['tool_error_rate']:.0%}",
           calls >= 50 and errors / calls > LIMITS["tool_error_rate"], "아래 \"자주 난 도구 오류\"")
    for message, count in top.most_common(10):
        if count >= LIMITS["same_error"]:
            signal("같은 도구 오류 반복", f"{count}건", LIMITS["same_error"], True, message)

    rejected = [a for a in agents if len(a.get("rejects", [])) >= LIMITS["rejects_per_agent"]]
    all_rejects = sum(len(a.get("rejects", [])) for a in agents)
    metrics["rejects"] = all_rejects
    signal("권한 거부를 여러 번 받은 에이전트", f"{len(rejected)}개 (거부 전체 {all_rejects}건)", f"에이전트당 {LIMITS['rejects_per_agent']}건",
           rejected, "; ".join(f"{label(a)} {a['rejects'][0].get('cmd', '')[:60]}" for a in rejected[:8]))
    loops = [a for a in agents if a.get("loop", 0) >= LIMITS["loop_len"]]
    signal("같은 명령을 연달아 반복한 에이전트", len(loops), f"연속 {LIMITS['loop_len']}회", loops,
           "; ".join(f"{label(a)} ×{a['loop']} {a.get('loop_cmd', '')[:60]}" for a in loops[:8]))
    sleepers = [a for a in agents if a.get("sleeps", 0) >= LIMITS["sleeps_per_agent"]]
    signal("sleep으로 기다린 횟수가 많은 에이전트", len(sleepers), f"{LIMITS['sleeps_per_agent']}회", sleepers,
           "; ".join(f"{label(a)} {a['sleeps']}회" for a in sleepers[:8]))
    big = [a for a in agents if a.get("max_context", 0) > LIMITS["max_context"]]
    signal("컨텍스트가 큰 인스턴스", len(big), f"{LIMITS['max_context'] // 1000}k", big,
           "; ".join(f"{label(a)} {a['max_context'] // 1000}k 지시 {a.get('instructions', 0)}회" for a in big[:8]))
    resumed = [a for a in agents if a.get("instructions", 0) >= LIMITS["instructions"]]
    share = sum(weighted(a["tokens"]) for a in resumed) / total
    signal("지시를 여러 번 받은 인스턴스", f"{len(resumed)}개, 토큰의 {share:.0%}", f"지시 {LIMITS['instructions']}회", resumed,
           "; ".join(f"{label(a)} {a['instructions']}회" for a in sorted(resumed, key=lambda a: -a["instructions"])[:8]))
    for kind, row in metrics["by_type"].items():
        if row["median_first_context"] > LIMITS["first_context"] and row["n"] >= 3:
            signal(f"첫 턴 컨텍스트 — {kind}", f"{row['median_first_context'] // 1000}k", f"{LIMITS['first_context'] // 1000}k", True,
                   "사전 로드하는 스킬과 브리프의 크기를 본다")
    silent = [a for a in agents if not a.get("reported") and a.get("turns", 0) > 0]
    signal("보고 없이 끝난 에이전트", len(silent), 0, silent, "; ".join(label(a) for a in silent[:10]))
    forks = [a for a in agents if a.get("fork") or (a.get("depth") or 1) >= 2 and a.get("agent_type") != "investigator"]
    signal("서브에이전트가 investigator 말고 다른 것을 띄움", len(forks), 0, forks, "; ".join(label(a) for a in forks[:10]))
    limited = [a for a in agents if a.get("api_errors", 0)]
    signal("API 오류(사용량 한도 등)를 겪은 에이전트", len(limited), 0, len(limited) >= 3, "; ".join(label(a) for a in limited[:10]))

    expected = expected_skills()
    missing: Counter = Counter()
    for agent in agents:
        want = expected.get(agent.get("agent_type") or "", [])
        have = set(agent.get("skills", []))
        if not want or agent.get("fork"):
            continue
        for skill in want:
            if skill not in have and skill.split(":")[-1] not in {h.split(":")[-1] for h in have}:
                missing[f"{agent['agent_type']} ← {skill}"] += 1
    metrics["missing_skills"] = dict(missing)
    signal("정의의 스킬이 로드되지 않은 호출", sum(missing.values()), 0, missing,
           "; ".join(f"{k} {v}회" for k, v in missing.most_common(10)) + " — 플러그인 스킬이면 플러그인이 켜져 있었는지 본다")
    return metrics, signals


def note_lines(run: str) -> list[str]:
    path = ROOT / "_tasks" / run / "notes.md"
    if not path.exists():
        return []
    return [f"notes.md:{n}: {line.strip()[:200]}" for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
            if NOTE_RE.search(line)]


def local_changes() -> list[str]:
    result = subprocess.run([sys.executable, str(HERE / "harness-manifest.py"), "status", str(ROOT)],
                            capture_output=True, text=True, check=False)
    return result.stdout.splitlines() if result.returncode == 0 else [result.stderr.strip() or "설치 기록을 읽지 못했다"]


def cmd_run(args) -> int:
    ledger_path = ROOT / "_tasks" / args.run / "tasks.json"
    if not ledger_path.exists():
        raise SystemExit(f"원장이 없다: {ledger_path}")
    data = json.loads(ledger_path.read_text(encoding="utf-8"))
    created = parse_ts(str(data.get("created", "")).replace(" ", "T"))
    ids = {t["id"] for t in data["tasks"]}
    agents = []
    for agent in load_agents(args.scan, created, args.projects_dir):
        first = parse_ts(agent.get("first") or "")
        in_run = bool(set(agent.get("tasks", [])) & ids)
        # 브리프에 task 번호가 없는 호출(조사 위임 등)은 run이 시작된 뒤의 것이면 이 run의 것으로 본다
        if in_run or (not agent.get("tasks") and created and first and first >= created):
            agents.append(agent)
    ledger_metrics, signals = audit_ledger(data)
    agent_metrics, agent_signals = audit_agents(agents, data) if agents else ({}, [])
    signals += agent_signals
    notes, changes = note_lines(args.run), local_changes()
    flagged = [s for s in signals if s["flagged"]]

    HARNESS_DIR.joinpath("audits").mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    out = {"run": args.run, "at": stamp, "run_status": data.get("status"), "ledger": ledger_metrics, "agents": agent_metrics,
           "signals": signals, "notes": notes, "local_changes": changes}
    (HARNESS_DIR / "audits" / f"{args.run}.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [f"# 하네스 감사 — {args.run} ({stamp})", "",
             f"task {ledger_metrics['tasks']}개 {ledger_metrics['status']}, 종류 {ledger_metrics['kinds']}. "
             f"서브에이전트 기록 {len(agents)}개" + ("" if agents else " (없음 — hook 요약이 없으면 --scan으로 세션 기록을 읽는다)") + ".", "",
             "이 파일은 어디를 봐야 하는지 가리킬 뿐이다. 원인은 신호가 가리키는 원본(원장 로그, notes, 보고서, 에이전트 기록)을 읽고 판단한다.", "",
             f"## 임계값을 넘은 신호 {len(flagged)}개", "", "| 신호 | 값 | 임계값 | 볼 곳 |", "|---|---|---|---|"]
    lines += [f"| {s['signal']} | {s['value']} | {s['limit']} | {str(s['where']).replace('|', '/')} |" for s in flagged] or ["| 없음 | | | |"]
    lines += ["", "## 넘지 않은 신호", "", "| 신호 | 값 | 임계값 |", "|---|---|---|"]
    lines += [f"| {s['signal']} | {s['value']} | {s['limit']} |" for s in signals if not s["flagged"]]
    if agent_metrics:
        lines += ["", "## 에이전트 종류별", "", "| 종류 | 호출 | 토큰 비율(추정) | 중앙 소요(분) | 첫 턴 컨텍스트 |", "|---|---|---|---|---|"]
        lines += [f"| {k} | {v['n']} | {v['share']:.0%} | {v['median_minutes']} | {v['median_first_context'] // 1000}k |"
                  for k, v in sorted(agent_metrics["by_type"].items(), key=lambda kv: -kv[1]["share"])]
        lines += ["", f"일의 종류별 토큰 비율(추정): {agent_metrics['by_kind']}", "", "## 자주 난 도구 오류", ""]
        lines += [f"- {count}건 — {message}" for message, count in agent_metrics["top_errors"].items()] or ["- 없음"]
        if agents:
            lines += ["", "## 에이전트 기록 위치", ""] + [f"- {a.get('agent_type')} {','.join(a.get('tasks') or [])} — {a.get('transcript')}"
                                                         for a in sorted(agents, key=lambda a: -weighted(a["tokens"]))[:15]]
    lines += ["", f"## 리더 메모에서 하네스를 가리킬 수 있는 줄 {len(notes)}개", ""] + [f"- {n}" for n in notes[:80]]
    lines += ["", "## 이 프로젝트에서 바뀐 하네스 파일", ""] + [f"- {c}" for c in changes]
    path = HARNESS_DIR / "audits" / f"{args.run}.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"감사 보고: {path.relative_to(ROOT)}")
    print(f"임계값을 넘은 신호 {len(flagged)}개, 메모에서 볼 줄 {len(notes)}개, 서브에이전트 기록 {len(agents)}개")
    for s in flagged:
        print(f"  - {s['signal']}: {s['value']} (임계값 {s['limit']})")
    return 0


# ── lint ──────────────────────────────────────────────────────────────────

def cmd_lint(_args) -> int:
    claude = ROOT / ".claude"
    problems, warnings = [], []
    skills = {p.parent.name for p in (claude / "skills").glob("*/SKILL.md")}
    for path in sorted((claude / "skills").glob("*/SKILL.md")):
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(ROOT)
        front = re.match(r"---\n(.*?)\n---\n", text, re.S)
        if not front:
            problems.append(f"{rel}: 머리(frontmatter)가 없다")
            continue
        name = re.search(r"^name:\s*(.+)$", front.group(1), re.M)
        if not name or name.group(1).strip() != path.parent.name:
            problems.append(f"{rel}: name이 폴더 이름({path.parent.name})과 다르다")
        if not re.search(r"^description:\s*\S", front.group(1), re.M):
            problems.append(f"{rel}: description이 없다")
        body_lines = text[front.end():].count("\n")
        if body_lines > LIMITS["skill_lines"]:
            warnings.append(f"{rel}: 본문 {body_lines}줄 — {LIMITS['skill_lines']}줄을 넘으면 references/로 나눈다")
        # 본문이 가리키는 이 스킬의 파일이 실제로 있는지
        for ref in set(re.findall(r"`((?:references|scripts|templates)/[\w./-]+)`", text)):
            if not (path.parent / ref).exists():
                problems.append(f"{rel}: 가리키는 파일이 없다 — {ref}")
    for path in sorted((claude / "agents").glob("*.md")):
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(ROOT)
        front = re.match(r"---\n(.*?)\n---\n", text, re.S)
        if not front:
            problems.append(f"{rel}: 머리(frontmatter)가 없다")
            continue
        name = re.search(r"^name:\s*(.+)$", front.group(1), re.M)
        if not name or name.group(1).strip() != path.stem:
            problems.append(f"{rel}: name이 파일 이름과 다르다")
        for key in ("description", "model", "effort"):
            if not re.search(rf"^{key}:\s*\S", front.group(1), re.M):
                problems.append(f"{rel}: {key}가 없다")
        block = re.search(r"^skills:\n((?:[ \t]+- .*\n?)+)", front.group(1) + "\n", re.M)
        for line in block.group(1).splitlines() if block else []:
            skill = line.strip()[2:].strip()
            # 플러그인 스킬(이름에 ':')과 Claude Code에 들어 있는 스킬은 이 저장소에 없다
            if ":" not in skill and skill not in skills and skill not in BUILTIN_SKILLS:
                problems.append(f"{rel}: skills의 {skill}이 .claude/skills에 없다")
    for path in sorted((claude / "skills").glob("*/scripts/*.py")):
        result = subprocess.run([sys.executable, "-c", "import ast,sys; ast.parse(open(sys.argv[1], encoding='utf-8').read())", str(path)],
                                capture_output=True, text=True, check=False)
        if result.returncode != 0:
            problems.append(f"{path.relative_to(ROOT)}: 파이썬 문법 오류 — {result.stderr.strip().splitlines()[-1]}")
    for line in warnings:
        print(f"경고  {line}")
    for line in problems:
        print(f"문제  {line}")
    print(f"에이전트 {len(list((claude / 'agents').glob('*.md')))}개, 스킬 {len(skills)}개 검사 — 문제 {len(problems)}개, 경고 {len(warnings)}개")
    return 1 if problems else 0


# 에이전트 정의가 skills에 적지만 저장소에는 없는, Claude Code에 들어 있는 스킬
BUILTIN_SKILLS = {"dataviz"}


# ── trend ─────────────────────────────────────────────────────────────────

def cmd_trend(_args) -> int:
    rows = []
    for path in sorted((HARNESS_DIR / "audits").glob("*.json"), key=lambda p: p.stat().st_mtime):
        data = json.loads(path.read_text(encoding="utf-8"))
        values = {s["signal"]: s["value"] for s in data.get("signals", [])}
        rows.append((data.get("run"), data.get("at"), len([s for s in data.get("signals", []) if s["flagged"]]), values))
    if not rows:
        print("감사 기록이 없다. harness-audit.py run <run>을 먼저 돌린다")
        return 0
    names = ["판정 뒤 재작업으로 간 대상", "finding 가운데 major", "토큰 가운데 판정과 재작업", "도구 오류 비율",
             "컨텍스트가 큰 인스턴스", "지시를 여러 번 받은 인스턴스", "failed에서 바로 닫은 task", "보고 없이 끝난 에이전트"]
    print("| run | 감사 시각 | 넘은 신호 | " + " | ".join(names) + " |")
    print("|---|---|---|" + "---|" * len(names))
    for run, at, flagged, values in rows:
        print(f"| {run} | {at} | {flagged} | " + " | ".join(str(values.get(n, "-")) for n in names) + " |")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("record").set_defaults(func=cmd_record)
    p = sub.add_parser("run")
    p.add_argument("run")
    p.add_argument("--scan", action="store_true", help="hook 요약이 없는 에이전트를 세션 기록 폴더에서 찾아 읽는다")
    p.add_argument("--projects-dir", type=Path, help="세션 기록 폴더(기본: ~/.claude/projects/<이 프로젝트>)")
    p.set_defaults(func=cmd_run)
    sub.add_parser("lint").set_defaults(func=cmd_lint)
    sub.add_parser("trend").set_defaults(func=cmd_trend)
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
