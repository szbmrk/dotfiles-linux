#!/usr/bin/env python3
"""Lets deletions run only inside the session's workspace or a temp directory."""

import glob
import json
import os
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True

from shell_command import (  # noqa: E402
    COMPOUND,
    HEREDOC,
    SHELLS,
    compound_depth,
    git_command,
    heredoc_scripts,
    nested_scripts,
    segments,
    strip_wrappers,
)

DELETE_WORD = re.compile(r"(^|[\s;&|(`])(\S*/)?(rm|rmdir|unlink|shred)\s|\s-delete\b|\bgit\s+clean\b", re.MULTILINE)
ASSIGNMENT = re.compile(r"([A-Za-z_]\w*)=(.*)", re.DOTALL)
VARIABLE = re.compile(r"\$(?:\{(\w+)\}|(\w+))")
PLAIN_PATH = re.compile(r"/[\w./+@%,:=-]*")
DELETERS = {"rm", "rmdir", "unlink", "shred"}
HINT = (
    "Delete only paths inside this workspace ({root}) or a temp directory, written literally "
    "or through a variable this command sets once to an absolute path (no command substitution or xargs). If this path really has to go, stop and ask the user."
)


def block(reason: str, root: str) -> None:
    print(f"Deletion blocked: {reason} {HINT.format(root=root)}", file=sys.stderr)
    sys.exit(2)


class Variables:
    """Holds the variables whose value is certain at the current point of the command.

    One set conditionally, in a subshell or more than once stays unknown:
    `cd x && S=/tmp/a; rm -rf $S/*` would delete `/*` when the cd fails.
    """

    def __init__(self, command: str):
        self.command = command
        self.certain = {}
        self.chained = {}
        self.usable = not re.search(r"(^|[\s;&|(])(eval|source|\.)\s", command)

    def expand(self, text: str) -> str:
        known = {**self.certain, **self.chained}
        return VARIABLE.sub(lambda match: known.get(match[1] or match[2], match[0]), text)

    def set_once(self, name: str) -> bool:
        assigned = re.findall(rf"(?<!\w){name}(?:\[[^\]]*\])?\+?=", self.command)
        named = re.findall(rf"(?<![\w$/.{{-]){name}(?![\w/.=+\[-])", self.command)
        return len(assigned) == 1 and not named

    def advance(self, before: str, tokens, after: str) -> None:
        in_chain = before.startswith("&&")
        if not in_chain:
            self.chained = {}
        if tokens[0] in COMPOUND or set(before) & set("()"):
            self.usable = False
        assignments = [ASSIGNMENT.fullmatch(token) for token in (tokens[1:] if tokens[0] == "export" else tokens)]
        runs_here = (in_chain or not before.strip(";")) and after.startswith((";", "&&"))
        if not (self.usable and runs_here and assignments and all(assignments)):
            return
        for assignment in assignments:
            name, value = assignment[1], self.expand(assignment[2])
            if PLAIN_PATH.fullmatch(value) and self.set_once(name):
                (self.chained if in_chain else self.certain)[name] = value


def workspace_root(cwd: str) -> str:
    base = os.environ.get("CLAUDE_PROJECT_DIR") or cwd
    result = subprocess.run(["git", "-C", base, "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    return os.path.realpath(result.stdout.strip() if result.returncode == 0 else base)


def temp_roots():
    roots = {"/tmp", "/var/tmp", tempfile.gettempdir(), os.environ.get("TMPDIR", "/tmp")}
    return {os.path.realpath(root) for root in roots if root}


def inside(path: str, root: str) -> bool:
    return path != root and path.startswith(root.rstrip("/") + "/")


def check_target(raw: str, cwd, root: str) -> None:
    if any(char in raw for char in "$`{}"):
        block(f"`{raw}` is not a literal path.", root)
    expanded = os.path.expanduser(raw)
    if not os.path.isabs(expanded):
        if cwd is None:
            block(f"`{raw}` is relative to a directory the guard cannot follow.", root)
        expanded = os.path.join(cwd, expanded)
    matches = glob.glob(expanded) if glob.has_magic(expanded) else [expanded]
    for match in matches:
        lexical = os.path.normpath(match)
        resolved = os.path.realpath(match) if match.endswith("/") else os.path.join(
            os.path.realpath(os.path.dirname(lexical)), os.path.basename(lexical))
        for path in {lexical, resolved}:
            if path == root or root.startswith(path.rstrip("/") + "/"):
                block(f"`{raw}` is the workspace root or one of its parents.", root)
            git_dir = os.path.join(root, ".git")
            if path == git_dir or path.startswith(git_dir + "/"):
                block(f"`{raw}` reaches the repository's .git.", root)
            if not (inside(path, root) or any(inside(path, temp) for temp in temp_roots())):
                block(f"`{raw}` resolves to {path}, outside the workspace.", root)


def operands(arguments):
    found, options_done = [], False
    for argument in arguments:
        if argument == "--" and not options_done:
            options_done = True
        elif argument.startswith("-") and not options_done and argument != "-":
            continue
        else:
            found.append(argument)
    return found


def deletes(arguments) -> bool:
    """Tells whether the command that find or xargs runs deletes files."""
    names = {os.path.basename(argument) for argument in arguments}
    return bool(names & DELETERS) or bool(names & SHELLS and DELETE_WORD.search(" ".join(arguments)))


def find_deletes(arguments) -> bool:
    commands = [arguments[i + 1 :] for i, a in enumerate(arguments) if a in {"-exec", "-execdir", "-ok", "-okdir"}]
    return "-delete" in arguments or any(deletes(command) for command in commands)


def check_command(command: str, cwd, root: str) -> None:
    for script in heredoc_scripts(command):
        check_command(script, cwd, root)
    try:
        parsed = list(segments(command))
    except ValueError:
        if DELETE_WORD.search(command):
            block("the command could not be parsed.", root)
        return
    variables = Variables(HEREDOC.sub("", command))
    depth = 0
    for before, raw_tokens, after in parsed:
        variables.advance(before, raw_tokens, after)
        depth += compound_depth(raw_tokens)
        for script in nested_scripts(raw_tokens):
            check_command(script, cwd, root)
        tokens = strip_wrappers(raw_tokens)
        if not tokens:
            continue
        name, arguments = os.path.basename(tokens[0]), tokens[1:]
        git = git_command(tokens)
        if name in {"cd", "pushd"}:
            target = variables.expand(arguments[-1]) if arguments else "~"
            if depth > 0 or any(char in target for char in "$`") or target == "-":
                cwd = None
            elif cwd is not None or os.path.isabs(os.path.expanduser(target)):
                cwd = os.path.normpath(os.path.join(cwd or "/", os.path.expanduser(target)))
        elif name == "xargs" and deletes(arguments):
            block("xargs hides which paths get deleted.", root)
        elif name in DELETERS:
            for target in operands(arguments):
                check_target(variables.expand(target), cwd, root)
        elif name == "find" and find_deletes(arguments):
            starts = []
            for argument in arguments:
                if argument.startswith(("-", "(", "!")):
                    break
                starts.append(argument)
            for target in starts or ["."]:
                check_target(variables.expand(target), cwd, root)
        elif git and git[0] == "clean" and not any(re.fullmatch(r"-\w*n\w*|--dry-run", flag) for flag in git[1]):
            block("`git clean` deletes untracked work such as .env files; remove specific paths with rm.", root)


def main() -> None:
    payload = json.load(sys.stdin)
    command = payload.get("tool_input", {}).get("command", "")
    cwd = os.path.realpath(payload.get("cwd") or os.getcwd())
    check_command(command, cwd, workspace_root(cwd))


main()
