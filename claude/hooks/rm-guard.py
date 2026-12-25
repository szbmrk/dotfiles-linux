#!/usr/bin/env python3
"""Lets deletions run only inside the session's workspace or a temp directory."""

import glob
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile

SEPARATOR_CHARS = set(";&|()\n")
WRAPPERS = {"sudo", "env", "command", "builtin", "nice", "nohup", "time", "stdbuf", "rtk", "exec"}
VALUE_FLAGS = {"sudo": {"-u", "-g", "-C", "-h"}, "env": {"-u", "-C"}, "nice": {"-n"}, "stdbuf": {"-i", "-o", "-e"}}
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n.*?^\s*\2\s*$", re.DOTALL | re.MULTILINE)
DELETE_WORD = re.compile(r"(^|[\s;&|(`])(\S*/)?(rm|rmdir|unlink|shred)\s|\s-delete\b|\bgit\s+clean\b", re.MULTILINE)
ASSIGNMENT = re.compile(r"([A-Za-z_]\w*)=(.*)", re.DOTALL)
VARIABLE = re.compile(r"\$(?:\{(\w+)\}|(\w+))")
PLAIN_PATH = re.compile(r"/[\w./+@%,:=-]*")
COMPOUND = {"if", "then", "elif", "else", "for", "while", "until", "do", "case", "select", "function", "{", "!"}
SHELLS = {"bash", "sh", "zsh", "dash", "fish"}
DELETERS = {"rm", "rmdir", "unlink", "shred"}
HINT = (
    "Delete only paths inside this workspace ({root}) or a temp directory, written literally "
    "or through a variable this command sets once to an absolute path (no command substitution or xargs). If this path really has to go, stop and ask the user."
)


def block(reason: str, root: str) -> None:
    print(f"Deletion blocked: {reason} {HINT.format(root=root)}", file=sys.stderr)
    sys.exit(2)


def segments(command: str):
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|()\n")
    lexer.whitespace_split = True
    before, current = ";", []
    for token in lexer:
        if set(token) <= SEPARATOR_CHARS:
            separator = token.replace("\n", "")
            if current:
                yield before, current, separator
                before, current = separator, []
            else:
                before += separator
        else:
            current.append(token)
    if current:
        yield before, current, ";"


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


def strip_wrappers(tokens):
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if "=" in token and not token.startswith("-") and token.split("=", 1)[0].isidentifier():
            index += 1
        elif token == "timeout":
            index += 1
            while index < len(tokens) and tokens[index].startswith("-"):
                index += 1
            index += 1
        elif os.path.basename(token) in WRAPPERS:
            name = os.path.basename(token)
            index += 1
            while index < len(tokens) and (tokens[index].startswith("-") or (name == "env" and "=" in tokens[index])):
                index += 2 if tokens[index] in VALUE_FLAGS.get(name, set()) else 1
        else:
            break
    return tokens[index:]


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


def check_command(command: str, cwd, root: str) -> None:
    command = HEREDOC.sub(r"<<\1\2\1", command).replace("\\\n", " ").replace("\n", "\n;\n")
    try:
        parsed = list(segments(command))
    except ValueError:
        if DELETE_WORD.search(command):
            block("the command could not be parsed.", root)
        return
    variables = Variables(command)
    for before, raw_tokens, after in parsed:
        variables.advance(before, raw_tokens, after)
        tokens = strip_wrappers(raw_tokens)
        if not tokens:
            continue
        name, arguments = os.path.basename(tokens[0]), tokens[1:]
        if name in {"cd", "pushd"}:
            target = variables.expand(arguments[-1]) if arguments else "~"
            if any(char in target for char in "$`") or target == "-":
                cwd = None
            elif cwd is not None or os.path.isabs(os.path.expanduser(target)):
                cwd = os.path.normpath(os.path.join(cwd or "/", os.path.expanduser(target)))
        elif name in SHELLS and "-c" in arguments:
            position = arguments.index("-c") + 1
            if position < len(arguments):
                check_command(arguments[position], cwd, root)
        elif name == "xargs" and any(os.path.basename(t) in DELETERS for t in arguments):
            block("xargs hides which paths get deleted.", root)
        elif name in DELETERS:
            for target in operands(arguments):
                check_target(variables.expand(target), cwd, root)
        elif name == "find" and ({"-delete", "-exec", "-execdir", "-ok"} & set(arguments)):
            starts = []
            for argument in arguments:
                if argument.startswith(("-", "(", "!")):
                    break
                starts.append(argument)
            for target in starts or ["."]:
                check_target(variables.expand(target), cwd, root)
        elif name == "git" and "clean" in arguments and not ({"-n", "--dry-run"} & set(arguments)):
            block("`git clean` deletes untracked work such as .env files; remove specific paths with rm.", root)


def main() -> None:
    payload = json.load(sys.stdin)
    command = payload.get("tool_input", {}).get("command", "")
    cwd = os.path.realpath(payload.get("cwd") or os.getcwd())
    check_command(command, cwd, workspace_root(cwd))


main()
