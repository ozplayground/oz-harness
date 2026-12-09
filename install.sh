#!/usr/bin/env bash
# 하네스를 대상 프로젝트에 설치하거나 갱신한다.
#   ./install.sh <대상 프로젝트 경로> [--overwrite]
# 다시 돌리면 갱신이다. 설정은 합치고, 에이전트·스킬은 설치 기록(.claude/harness.json)과
# 비교해 그 프로젝트에서 고친 파일은 그대로 둔다. --overwrite는 고친 파일도 원본으로 바꾸고
# 바꾸기 전 것을 .claude/harness-backup/에 둔다.
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
DST=""
OVERWRITE=""
for arg in "$@"; do
  case "$arg" in
    --overwrite) OVERWRITE="--overwrite" ;;
    -*) echo "모르는 옵션: $arg" >&2; exit 1 ;;
    *) DST="$arg" ;;
  esac
done
if [ -z "$DST" ]; then
  echo "사용법: $0 <대상 프로젝트 경로> [--overwrite]" >&2
  exit 1
fi
if [ ! -d "$DST" ]; then
  echo "대상 경로가 없다: $DST" >&2
  exit 1
fi
DST="$(cd "$DST" && pwd)"
if [ "$DST" = "$SRC" ]; then
  echo "하네스 소스 자신에는 설치하지 않는다" >&2
  exit 1
fi

echo "설치: $SRC → $DST"

# 1. 에이전트·스킬 — 설치 기록과 비교해 그 프로젝트에서 고친 파일은 두고 나머지를 원본으로 맞춘다
mkdir -p "$DST/.claude"
python3 "$SRC/.claude/skills/harness-improvement/scripts/harness-manifest.py" install "$SRC" "$DST" $OVERWRITE

# 2. CLAUDE.md — 없으면 템플릿 복사, 있으면 하네스 절만 덧붙이거나 갱신
MARK_BEGIN="<!-- oz-harness begin -->"
MARK_END="<!-- oz-harness end -->"
# 이름을 바꾸기 전(task-driven-harness)에 설치한 프로젝트의 표시. 있으면 새 표시로 바꿔 놓고 갱신한다
if [ -f "$DST/CLAUDE.md" ] && grep -q "<!-- task-driven-harness begin -->" "$DST/CLAUDE.md"; then
  sed -i.bak -e "s|<!-- task-driven-harness begin -->|$MARK_BEGIN|" -e "s|<!-- task-driven-harness end -->|$MARK_END|" "$DST/CLAUDE.md"
  rm -f "$DST/CLAUDE.md.bak"
fi
if [ ! -f "$DST/CLAUDE.md" ]; then
  { echo "$MARK_BEGIN"; cat "$SRC/CLAUDE.template.md"; echo "$MARK_END"; } > "$DST/CLAUDE.md"
  echo "  CLAUDE.md 생성"
elif grep -q "$MARK_BEGIN" "$DST/CLAUDE.md"; then
  python3 - "$DST/CLAUDE.md" "$SRC/CLAUDE.template.md" "$MARK_BEGIN" "$MARK_END" <<'EOF'
import sys
p, t, b, e = sys.argv[1:5]
s = open(p, encoding="utf-8").read()
new = b + "\n" + open(t, encoding="utf-8").read() + e
i, j = s.index(b), s.index(e) + len(e)
open(p, "w", encoding="utf-8").write(s[:i] + new + s[j:])
EOF
  echo "  CLAUDE.md 하네스 절 갱신"
else
  { echo; echo "$MARK_BEGIN"; cat "$SRC/CLAUDE.template.md"; echo "$MARK_END"; } >> "$DST/CLAUDE.md"
  echo "  CLAUDE.md에 하네스 절 덧붙임"
fi

# 3. settings.json — 하네스의 settings.json(마켓플레이스·플러그인)과 실행 요약 hook을 대상 설정과 합친다
python3 - "$DST/.claude/settings.json" "$SRC/.claude/settings.json" <<'EOF'
import json, os, sys
p, src = sys.argv[1], sys.argv[2]
data = {}
if os.path.exists(p):
    with open(p, encoding="utf-8") as f:
        data = json.load(f)
with open(src, encoding="utf-8") as f:
    mine = json.load(f)
for key in ("extraKnownMarketplaces", "enabledPlugins"):
    data.setdefault(key, {}).update(mine.get(key, {}))
# 서브에이전트가 끝날 때마다 실행 요약을 남기는 hook. 이미 있으면 다시 넣지 않는다
command = 'python3 "${CLAUDE_PROJECT_DIR}/.claude/skills/harness-improvement/scripts/harness-audit.py" record'
groups = data.setdefault("hooks", {}).setdefault("SubagentStop", [])
if not any("harness-audit.py" in h.get("command", "") for g in groups for h in g.get("hooks", [])):
    groups.append({"hooks": [{"type": "command", "command": command, "timeout": 30}]})
with open(p, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)
    f.write("\n")
EOF
echo "  .claude/settings.json 합침 (마켓플레이스·플러그인, 실행 요약 hook)"

# 4. .mcp.json — context7 MCP 서버 (기존 서버와 합친다)
python3 - "$DST/.mcp.json" "$SRC/.mcp.json" <<'EOF'
import json, os, sys
p, src = sys.argv[1], sys.argv[2]
data = {}
if os.path.exists(p):
    with open(p, encoding="utf-8") as f:
        data = json.load(f)
with open(src, encoding="utf-8") as f:
    servers = json.load(f)["mcpServers"]
data.setdefault("mcpServers", {}).update(servers)
with open(p, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)
    f.write("\n")
EOF
echo "  .mcp.json에 context7 서버 등록"

# 5. .gitignore
touch "$DST/.gitignore"
for line in "_tasks/" ".worktrees/" ".claude/harness-backup/"; do
  grep -qxF "$line" "$DST/.gitignore" || echo "$line" >> "$DST/.gitignore"
done
echo "  .gitignore에 _tasks/, .worktrees/, .claude/harness-backup/"

# 6. git 확인
if git -C "$DST" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo "  git 저장소 확인"
else
  echo "  주의: git 저장소가 아니다. git-workflow를 쓰려면 git init이 필요하다"
fi

echo "완료. 대상 프로젝트에서 새 세션을 열어야 하네스가 로드된다. 첫 세션에서 context7 MCP 서버 승인이 한 번 뜬다."
