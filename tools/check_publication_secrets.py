"""Block likely secrets on newly added lines of unpublished Git commits."""

import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
RULES = (
    ("签名链接", re.compile(
        r"[?&](?:x-amz-(?:signature|credential|security-token)|"
        r"x-goog-(?:signature|credential)|awsaccesskeyid|"
        r"x-oss-(?:signature|credential|security-token)|ossaccesskeyid)"
        r"=[^&#\s\"'<>]+", re.I)),
    ("AWS 访问密钥 ID", re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")),
    ("GitHub 令牌", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})\b")),
    ("API 密钥", re.compile(r"\b(?:sk-(?:proj-|ant-|or-v1-)?[A-Za-z0-9_-]{24,}|AIza[A-Za-z0-9_-]{35})\b")),
    ("私钥", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
)
HUNK = re.compile(r"^@@ .*? \+(\d+)(?:,\d+)? @@")


def reasons(line):
    # URLs in JSON/HTML can contain escaped delimiters.
    line = re.sub(r"\\u00(26|3d|3f)", lambda m: chr(int(m[1], 16)), line, flags=re.I)
    line = unquote(line.replace("&amp;", "&"))
    return [label for label, pattern in RULES if pattern.search(line)]


def git(root, *args):
    # Never forward git errors or raw patches: they might contain sensitive text.
    return subprocess.run(
        ["git", "--literal-pathspecs", *args], cwd=root, check=True,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    ).stdout.decode("utf-8", errors="replace")


def scan(root, base):
    base = git(root, "rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}").strip()
    commits = git(root, "rev-list", "--reverse", f"{base}..HEAD").splitlines()
    # A missing or stale base must not accidentally turn a required check into a no-op.
    git(root, "merge-base", base, "HEAD")
    seen = set()
    for commit in commits:
        parent = git(root, "rev-list", "--parents", "-n", "1", commit).split()
        if len(parent) < 2:
            raise ValueError("unexpected root commit")
        old = parent[1]
        paths = git(root, "diff", "--no-ext-diff", "--no-renames", "--name-only",
                    "--diff-filter=AMT", "-z", old, commit, "--").split("\0")
        for path in filter(None, paths):
            diff = git(root, "diff", "--no-ext-diff", "--no-textconv", "--no-renames",
                       "--text", "--unified=0", "--no-color", old, commit, "--", path)
            lineno = None
            for line in diff.split("\n"):
                hunk = HUNK.match(line)
                if hunk:
                    lineno = int(hunk[1])
                elif lineno is not None and line.startswith("+"):
                    for reason in reasons(line[1:]):
                        location = "(文件名含敏感格式)" if reasons(path) else ascii(path)[1:-1]
                        seen.add((location, lineno, reason))
                    lineno += 1
                elif lineno is not None and line.startswith(" "):
                    lineno += 1
    return sorted(seen)


def check(base, root=ROOT):
    try:
        hits = scan(root, base)
    except (OSError, subprocess.CalledProcessError, ValueError):
        print("ERROR: 无法检查待推送提交。请先获取目标分支；已阻止发布。", file=sys.stderr)
        return 1
    if hits:
        for path, lineno, reason in hits[:30]:
            print(f"ERROR: {path}:{lineno} ({reason})", file=sys.stderr)
        print(f"发现 {len(hits)} 处疑似敏感内容，已阻止发布。", file=sys.stderr)
        return 1
    print("待推送提交的凭证检查通过。")
    return 0
