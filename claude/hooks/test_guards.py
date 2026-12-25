#!/usr/bin/env python3
"""Runs both guards against sample commands: python3 ~/.claude/hooks/test_guards.py"""

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))

PUSH_BLOCKED = [
    "git push",
    "git push origin",
    "git push origin 2>&1",
    "git push --force origin x",
    "git push -fu origin x",
    "git push origin +x",
    "git push origin HEAD",
    "git push origin x:main",
    "git push origin $BRANCH",
    'git push origin "$(git branch --show-current)"',
    "git push origin $(git branch --show-current)",
    "git --git-dir /x/.git push origin main",
    "env git push --force origin x",
    "env FOO=1 git push origin main",
    "timeout 60 git push origin main",
    "timeout -k 5 60 git push origin main",
    "heavy git push origin main",
    "sudo -u me git push origin main",
    "/usr/bin/git push origin main",
    'bash -c "git push --force origin main"',
    'bash -lc "cd x && git push origin main"',
    "bash -o pipefail -c 'git push origin main'",
    'eval "git push origin main"',
    "bash <<'EOF'\ngit push origin main\nEOF",
    "if true; then git push origin main; fi",
    "for b in a; do git push origin main; done",
    "{ git push origin main; }",
    "! git push origin main",
    'echo "$(git push origin main)"',
    "echo a#b; git push origin main",
    "echo main | xargs git push origin",
    "git stash",
    "timeout 5 git stash pop",
    'bash -c "git stash"',
    "bash <<'EOF'\ngit stash\nEOF",
]
PUSH_ALLOWED = [
    "git push -u origin feature",
    "git push -u origin feature 2>&1 | tail -3",
    "timeout 60 git push origin feature",
    'bash -lc "git push origin feature"',
    "git stash list",
    "git status # don't git push yet",
    'git commit -m "explain git push origin main"',
    "git commit -m \"$(cat <<'EOF'\nstop git push origin main\nEOF\n)\"",
    "cat > run.sh <<'EOF'\ngit push origin main\nEOF",
    "cat > run.sh <<'EOF'\ngit stash\nEOF",
    "grep -rn 'git push' .",
    "awk '{print $(NF)}' file",
]
RM_BLOCKED = [
    "rm -rf ~/Documents",
    "rm -rf .",
    "rm -rf .git",
    "rm -rf $UNKNOWN/x",
    'bash -lc "rm -rf ~/Documents"',
    'eval "rm -rf ~/Documents"',
    "bash <<EOF\nrm -rf ~/Documents\nEOF",
    "if true; then rm -rf ~/Documents; fi",
    "for f in a; do rm -rf ~/Documents; done",
    "{ rm -rf ~/Documents; }",
    "timeout -k 5 60 rm -rf ~/Documents",
    "heavy rm -rf ~/Documents",
    'echo "$(rm -rf ~/Documents)"',
    "echo a#b; rm -rf ~/Documents",
    "find ~/Documents -delete",
    "find ~/Documents -exec rm {} +",
    "find ~/Documents -okdir rm {} ;",
    "find ~/Documents -exec sh -c 'rm \"$1\"' _ {} ;",
    "ls | xargs rm",
    "ls | xargs sh -c 'rm \"$@\"'",
    "git clean -fd",
    "git -C . clean -fdx",
    "if false; then cd /tmp/x; fi; rm -rf *",
    "for d in a; do if true; then cd /tmp/x; fi; done; rm -rf *",
]
RM_ALLOWED = [
    "rm -rf nvim/tmp-file",
    "rm -rf /tmp/x",
    "rm -rf /tmp/x 2> /dev/null",
    "rm -rf /tmp/x 2>&1",
    "S=/tmp/a; rm -rf $S/x",
    'bash -lc "rm -rf /tmp/x"',
    "if true; then rm -rf /tmp/x; fi",
    "for f in a; do echo $f; done; cd /tmp/x && rm -rf y",
    "find ~/Documents -exec ls -l {} +",
    "find ~/Documents -type f -exec grep -l x {} ;",
    "find /tmp/x -delete",
    "git clean -nd",
    "git checkout clean",
    "ls # don't rm ~/Documents",
    "cat > run.sh <<'EOF'\nrm -rf ~/Documents\nEOF",
]
CASES = [
    *(("git-push-guard.py", command, 2) for command in PUSH_BLOCKED),
    *(("git-push-guard.py", command, 0) for command in PUSH_ALLOWED),
    *(("rm-guard.py", command, 2) for command in RM_BLOCKED),
    *(("rm-guard.py", command, 0) for command in RM_ALLOWED),
]


def run(case):
    guard, command, expected = case
    payload = json.dumps({"tool_input": {"command": command}, "cwd": ROOT})
    result = subprocess.run(
        [sys.executable, os.path.join(HERE, guard)],
        input=payload,
        env={**os.environ, "CLAUDE_PROJECT_DIR": ROOT},
        capture_output=True,
        text=True,
    )
    return guard, command, expected, result


with ThreadPoolExecutor() as pool:
    failures = [outcome for outcome in pool.map(run, CASES) if outcome[3].returncode != outcome[2]]
for guard, command, expected, result in failures:
    print(f"{guard}: expected {expected}, got {result.returncode}: {command!r} {result.stderr.strip()[-200:]}")
print(f"{len(CASES) - len(failures)}/{len(CASES)} passed")

with open(os.path.join(os.path.dirname(HERE), "settings.json")) as settings:
    groups = json.load(settings)["hooks"]["PreToolUse"]
guards = [hook["command"] for group in groups for hook in group["hooks"] if "-guard.py" in hook["command"]]
fail_open = [
    command
    for command in guards
    if subprocess.run(command, shell=True, input="not json", capture_output=True, text=True).returncode != 2
]
print(f"{len(guards) - len(fail_open)}/{len(guards)} guards block when they crash")
sys.exit(bool(failures or fail_open or len(guards) != 2))
