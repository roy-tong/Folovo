#!/usr/bin/env python3
"""Keep account workspaces, credentials and local run data out of the public Folovo repo.

v1.5.2 removed an account operating workspace (drafts, raw data, scripts) from
the tree, but the files remain readable in every tag from v1.1.1 to v1.5.1.
Deleting is not the same as unpublishing. This guard stops the same classes of
file from coming back; it reports paths and pattern names only, never the
matched value.

Modes:
  --tracked   scan every file git tracks in the working tree (CI default)
  --staged    scan files staged for the next commit (pre-commit)
  --history   scan every path ever added on any ref (audit; fails until the
              history is rewritten or the files are accepted as public)
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "folovo.private-data-guard/1"
MAX_SCAN_BYTES = 2 * 1024 * 1024

# Path rules: a match is a defect regardless of content.
FORBIDDEN_PATH_RULES = (
    ("account_workspace", re.compile(r"(^|/)[^/]*公众号[^/]*/")),
    ("weekly_draft_pack", re.compile(r"(^|/)week-\d{4}-W\d{1,2}/")),
    ("env_file", re.compile(r"(^|/)\.env(\..+)?$")),
    ("cookie_file", re.compile(r"(?i)(^|/)[^/]*cookie[^/]*\.(json|txt|csv)$")),
    ("credential_file", re.compile(r"(?i)(^|/)[^/]*(credential|secret|token)[^/]*\.(json|ya?ml|txt)$")),
    ("local_feeds", re.compile(r"^config/feeds\.local\.json$")),
    ("browser_profile", re.compile(r"(^|/)profiles?/[^/]+/(Cookies|Login Data|Local State)$")),
    ("local_database", re.compile(r"(?i)\.(db|sqlite|sqlite3)$")),
    ("local_export", re.compile(r"^(runs|exports)/")),
)
ALLOWED_PATH_RULES = (
    re.compile(r"(?i)\.env\.example$"),
    re.compile(r"(?i)^tests/fixtures/[^/]*\.db$"),
)
TEXT_SUFFIXES = (
    ".py", ".md", ".json", ".jsonl", ".yaml", ".yml", ".toml", ".txt", ".csv",
    ".env", ".cfg", ".ini", ".sh", ".html", ".js", ".ts", ".xml", ".sql", ".log",
)
# Content rules: a match is a defect in any text file. Values are never printed.
SECRET_RULES = (
    ("openai_style_key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("private_key_block", re.compile(r"-----BEGIN (RSA |OPENSSH |EC |DSA )?PRIVATE KEY-----")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{20,}\.eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}\b")),
    ("assigned_secret", re.compile(
        r"(?i)\b(api[_-]?key|secret|access[_-]?token|password|passwd|app[_-]?secret)\b\s*[:=]\s*['\"][A-Za-z0-9._\-+/=]{16,}['\"]")),
    ("url_with_token", re.compile(
        r"https?://[^\s'\"<>]+[?&](access_)?token=[A-Za-z0-9._\-]{8,}", re.I)),
)


def _git(args: List[str], root: Path) -> List[str]:
    done = subprocess.run(["git", "-c", "core.quotepath=false", *args], cwd=str(root),
                          text=True, capture_output=True)
    if done.returncode != 0:
        raise RuntimeError("git %s failed: %s" % (" ".join(args), done.stderr.strip()[:300]))
    return [line for line in done.stdout.splitlines() if line.strip()]


def _git_z(args: List[str], root: Path) -> List[str]:
    done = subprocess.run(["git", "-c", "core.quotepath=false", *args], cwd=str(root),
                          text=True, capture_output=True)
    if done.returncode != 0:
        raise RuntimeError("git %s failed: %s" % (" ".join(args), done.stderr.strip()[:300]))
    return [p for p in done.stdout.split("\x00") if p]


def tracked_paths(root: Path = ROOT) -> List[str]:
    return _git_z(["ls-files", "-z"], root)


def staged_paths(root: Path = ROOT) -> List[str]:
    return _git_z(["diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR"], root)


def history_paths(root: Path = ROOT) -> List[str]:
    rows = _git(["log", "--all", "--format=", "--name-only", "--diff-filter=A"], root)
    seen: Dict[str, None] = {}
    for row in rows:
        if row.strip():
            seen.setdefault(row.strip(), None)
    return list(seen)


def path_findings(paths: Iterable[str]) -> List[Dict[str, str]]:
    findings: List[Dict[str, str]] = []
    for path in paths:
        if any(allowed.search(path) for allowed in ALLOWED_PATH_RULES):
            continue
        for name, rule in FORBIDDEN_PATH_RULES:
            if rule.search(path):
                findings.append({"kind": "forbidden_path", "rule": name, "path": path})
                break
    return findings


def content_findings(paths: Iterable[str], root: Path = ROOT) -> List[Dict[str, str]]:
    findings: List[Dict[str, str]] = []
    for path in paths:
        if not path.lower().endswith(TEXT_SUFFIXES):
            continue
        target = root / path
        try:
            if not target.is_file() or target.stat().st_size > MAX_SCAN_BYTES:
                continue
            text = target.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for name, rule in SECRET_RULES:
            if rule.search(text):
                findings.append({"kind": "secret_pattern", "rule": name, "path": path})
    return findings


def check(mode: str, root: Path = ROOT) -> Dict[str, object]:
    if mode == "tracked":
        paths, findings = tracked_paths(root), []
    elif mode == "staged":
        paths, findings = staged_paths(root), []
    elif mode == "history":
        paths, findings = history_paths(root), []
    else:
        raise ValueError("unknown mode %r" % mode)
    findings.extend(path_findings(paths))
    if mode != "history":
        findings.extend(content_findings(paths, root))
    seen: Set[str] = set()
    unique: List[Dict[str, str]] = []
    for row in findings:
        key = json.dumps(row, sort_keys=True)
        if key not in seen:
            seen.add(key)
            unique.append(row)
    return {
        "schema": SCHEMA,
        "mode": mode,
        "scanned_paths": len(paths),
        "findings": unique,
        "status": "FAIL" if unique else "PASS",
        "boundary": (
            "路径与密钥模式检查只说明这几类文件没有出现在扫描范围内；"
            "它不证明历史已清除，也不替代密钥轮换或人工审阅。"
        ),
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tracked", action="store_true", help="scan files tracked by git (default)")
    parser.add_argument("--staged", action="store_true", help="scan files staged for commit")
    parser.add_argument("--history", action="store_true", help="scan every path ever added on any ref")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    mode = "history" if args.history else "staged" if args.staged else "tracked"
    payload = check(mode)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print("private-data guard (%s): %s — %d paths scanned, %d findings"
              % (mode, payload["status"], payload["scanned_paths"], len(payload["findings"])))
        for row in payload["findings"]:
            print("  %-16s %-22s %s" % (row["kind"], row["rule"], row["path"]))
    return 0 if payload["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
