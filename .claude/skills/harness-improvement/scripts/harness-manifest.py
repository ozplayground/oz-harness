#!/usr/bin/env python3
"""하네스 설치 기록(.claude/harness.json)을 쓰고 읽는다. 표준 라이브러리만 사용한다.

설치 기록은 "원본의 어느 버전에서 어떤 파일을 받았는가"다. 파일마다 받은 때의 해시를
적어 두므로, 지금 파일과 비교하면 이 프로젝트에서 고친 파일을 가려낼 수 있다.

사용법:
  harness-manifest.py install <원본> <대상> [--overwrite]   # install.sh가 부른다
  harness-manifest.py status [<대상>]                        # 이 프로젝트에서 고친 파일 목록

install — 파일마다 셋을 비교한다: 받은 때(기록), 지금(대상), 원본.
  대상이 기록과 같다          → 원본으로 바꾼다(원본에서 없어졌으면 지운다)
  대상만 바뀌었다             → 그대로 둔다(프로젝트에서 고친 것)
  대상과 원본이 다 바뀌었다   → 대상을 두고 원본 것을 .claude/harness-incoming/에 둔다
  기록에 없는 대상 파일       → 그대로 둔다(프로젝트에서 더한 것)
  --overwrite                 → 고친 파일도 원본으로 바꾸고, 바꾸기 전 것을
                                .claude/harness-backup/<시각>/에 둔다
설치 기록이 없는 옛 설치는 고친 파일을 가려낼 수 없으므로, 원본과 다른 파일을
전부 harness-backup에 두고 원본으로 바꾼다. 원본에 없는 파일은 지우지 않는다.

status — 종료 코드 0. 한 줄에 "<상태>\t<경로>". 상태는 modified, added, deleted, incoming.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOTS = ("agents", "skills")           # .claude/ 아래에서 하네스가 소유하는 폴더
SKIP_DIRS = {"__pycache__"}
SKIP_FILES = {".DS_Store"}
MANIFEST = "harness.json"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def scan(claude_dir: Path) -> dict[str, str]:
    """.claude/ 아래 하네스 파일의 상대 경로 → 해시."""
    out: dict[str, str] = {}
    for root in ROOTS:
        base = claude_dir / root
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*")):
            if not p.is_file() or p.name in SKIP_FILES or SKIP_DIRS & set(p.parts):
                continue
            out[p.relative_to(claude_dir).as_posix()] = digest(p)
    return out


def load_manifest(claude_dir: Path) -> dict | None:
    path = claude_dir / MANIFEST
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def put(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def prune_empty(claude_dir: Path) -> None:
    for root in ROOTS:
        base = claude_dir / root
        if not base.is_dir():
            continue
        for d in sorted((p for p in base.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
            if not any(d.iterdir()):
                d.rmdir()


def cmd_install(args: argparse.Namespace) -> int:
    src_root, dst_root = Path(args.src).resolve(), Path(args.dst).resolve()
    src_dir, dst_dir = src_root / ".claude", dst_root / ".claude"
    dst_dir.mkdir(parents=True, exist_ok=True)
    version = (src_root / "VERSION").read_text(encoding="utf-8").strip()

    src, dst = scan(src_dir), scan(dst_dir)
    manifest = load_manifest(dst_dir)
    base: dict[str, str] = (manifest or {}).get("files", {})
    legacy = manifest is None and bool(dst)      # 설치 기록 없이 깔려 있는 옛 설치
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = dst_dir / "harness-backup" / stamp
    incoming = dst_dir / "harness-incoming"
    if incoming.exists():
        shutil.rmtree(incoming)                  # 지난 설치가 남긴 것은 이번 것으로 바꾼다

    kept, conflicts, backed, removed, written = [], [], [], [], 0
    for rel in sorted(set(src) | set(dst) | set(base)):
        s, d, b = src.get(rel), dst.get(rel), base.get(rel)
        target = dst_dir / rel
        if d is None:                            # 대상에 없다
            if s is not None and (b is None or args.overwrite or legacy):
                put(src_dir / rel, target)
                written += 1
            elif s is not None:
                kept.append(f"{rel} (프로젝트에서 지움)")
            continue
        if s == d:
            continue
        local_change = legacy or d != b          # 받은 뒤 이 프로젝트에서 바뀌었나(옛 설치는 알 수 없어 바뀐 것으로 본다)
        if s is None:                            # 원본에 없다
            if b is None:
                continue                         # 프로젝트에서 더한 파일. 옛 설치에서도 원본에 없는 것은 지우지 않는다
            if local_change and not args.overwrite:
                kept.append(f"{rel} (원본에서는 없어짐)")
                continue
            if local_change:
                put(target, backup / rel)
                backed.append(rel)
            target.unlink()
            removed.append(rel)
            continue
        if not local_change:                     # 원본만 바뀌었다
            put(src_dir / rel, target)
            written += 1
        elif args.overwrite or legacy:
            put(target, backup / rel)
            backed.append(rel)
            put(src_dir / rel, target)
            written += 1
        elif s == b:                             # 프로젝트에서만 바뀌었다
            kept.append(rel)
        else:                                    # 양쪽이 다 바뀌었다
            put(src_dir / rel, incoming / rel)
            conflicts.append(rel)
    prune_empty(dst_dir)

    out = {"name": "oz-harness", "version": version, "installed": datetime.now().strftime("%Y-%m-%d"),
           "files": src}
    (dst_dir / MANIFEST).write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"  .claude/agents, .claude/skills: 버전 {version}, 파일 {len(src)}개 가운데 {written}개를 쓰고 {len(removed)}개를 지움")
    if kept:
        print(f"  이 프로젝트에서 고친 파일 {len(kept)}개는 그대로 뒀다:")
        for rel in kept:
            print(f"    {rel}")
    if conflicts:
        print(f"  이 프로젝트와 원본이 둘 다 고친 파일 {len(conflicts)}개 — 프로젝트 것을 두고 원본 것을 .claude/harness-incoming/에 뒀다:")
        for rel in conflicts:
            print(f"    {rel}")
        print("    합치려면 프로젝트에서 '하네스 개선'을 요청한다(harness-improvement 스킬의 '원본 갱신 합치기')")
    if backed:
        why = "설치 기록이 없는 옛 설치라 " if legacy else ""
        print(f"  {why}원본과 다른 파일 {len(backed)}개를 .claude/harness-backup/{stamp}/에 두고 원본으로 바꿨다:")
        for rel in backed:
            print(f"    {rel}")
    return 0


def status(dst_root: Path) -> list[tuple[str, str]]:
    dst_dir = dst_root / ".claude"
    manifest = load_manifest(dst_dir)
    if manifest is None:
        raise SystemExit("설치 기록이 없다: .claude/harness.json (install.sh를 다시 돌리면 생긴다)")
    base, now = manifest["files"], scan(dst_dir)
    rows = []
    for rel in sorted(set(base) | set(now)):
        if rel not in now:
            rows.append(("deleted", rel))
        elif rel not in base:
            rows.append(("added", rel))
        elif now[rel] != base[rel]:
            rows.append(("modified", rel))
    incoming = dst_dir / "harness-incoming"
    if incoming.is_dir():
        rows += [("incoming", p.relative_to(incoming).as_posix()) for p in sorted(incoming.rglob("*")) if p.is_file()]
    return rows


def cmd_status(args: argparse.Namespace) -> int:
    root = Path(args.dst).resolve() if args.dst else Path(__file__).resolve().parents[4]
    manifest = load_manifest(root / ".claude")
    rows = status(root)
    print(f"# oz-harness {manifest['version']} (설치 {manifest['installed']}) — 이 프로젝트에서 바뀐 파일 {len(rows)}개")
    for state, rel in rows:
        print(f"{state}\t{rel}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("install")
    p.add_argument("src")
    p.add_argument("dst")
    p.add_argument("--overwrite", action="store_true")
    p.set_defaults(func=cmd_install)
    p = sub.add_parser("status")
    p.add_argument("dst", nargs="?")
    p.set_defaults(func=cmd_status)
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
