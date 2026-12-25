#!/usr/bin/env python3
"""Blocks force pushes, pushes to staging or main, and pushes that name no branch:
a bare `git push` follows the upstream, which can be origin/staging.
Blocks `git stash` too, except the read-only `list` and `show`.
"""

import json
import os
import re
import sys

sys.dont_write_bytecode = True

from shell_command import SHELLS, git_command, heredoc_scripts, nested_scripts, segments, strip_wrappers  # noqa: E402

PROTECTED = {"main", "staging"}
FORCE_LONG = ("--force", "--force-with-lease", "--force-if-includes", "--mirror", "--all", "--branches")
STASH = re.compile(r"\bgit(?:\s+-[Cc]\s+\S+|\s+--?[\w-]+)*\s+stash\b(?!\s+(?:list|show)\b)")
VALUE_OPTIONS = {"--repo", "-o", "--push-option", "--receive-pack", "--exec"}


def block(reason: str) -> None:
    print(f"Push blocked: {reason} Push a feature branch by name: git push -u origin <branch>.", file=sys.stderr)
    sys.exit(2)


def block_stash() -> None:
    print("git stash is blocked. Test another state of the code in a worktree or a scratch branch.", file=sys.stderr)
    sys.exit(2)


def push_arguments(tokens):
    command = strip_wrappers(tokens)
    if command and os.path.basename(command[0]) == "xargs":
        names = [os.path.basename(token) for token in command]
        command = command[names.index("git") :] if "git" in names else []
    git = git_command(command)
    return git[1] if git and git[0] == "push" else None


def check(arguments) -> None:
    positionals = []
    index = 0
    while index < len(arguments):
        argument = arguments[index]
        if argument == "--":
            positionals.extend(arguments[index + 1 :])
            break
        if argument.startswith("--"):
            if argument.split("=", 1)[0] in FORCE_LONG:
                block(f"`{argument}` is not allowed.")
            if argument in VALUE_OPTIONS:
                index += 1
        elif argument.startswith("-") and len(argument) > 1:
            if "f" in argument[1:]:
                block(f"`{argument}` forces the push.")
            if argument in VALUE_OPTIONS:
                index += 1
        else:
            positionals.append(argument)
        index += 1

    if len(positionals) < 2:
        block("the command names no branch, so it would follow the upstream.")
    for refspec in positionals[1:]:
        if refspec.startswith("+"):
            block(f"`{refspec}` forces the push.")
        if "$" in refspec or "`" in refspec:
            block(f"`{refspec}` is not a literal branch name.")
        source, _, destination = refspec.partition(":")
        target = destination or source
        if target in {"HEAD", "@"}:
            block(f"`{refspec}` pushes whatever branch is checked out.")
        if target.removeprefix("refs/heads/") in PROTECTED:
            block(f"`{refspec}` targets a protected branch.")


def check_stash(tokens) -> None:
    runs_shell = any(
        os.path.basename(token) in SHELLS and re.fullmatch(r"-\w*c", flag) for token, flag in zip(tokens, tokens[1:])
    )
    for position, token in enumerate(tokens):
        nested = runs_shell or "$(" in token or "`" in token
        if nested and STASH.search(token):
            block_stash()
        if os.path.basename(token) != "git":
            continue
        index = position + 1
        while index < len(tokens) and tokens[index].startswith("-"):
            index += 2 if tokens[index] in {"-C", "-c"} else 1
        if tokens[index : index + 1] == ["stash"]:
            action = tokens[index + 1] if index + 1 < len(tokens) else ""
            if not re.match(r"(list|show)(\W|$)", action):
                block_stash()


def check_command(command: str) -> None:
    for script in heredoc_scripts(command):
        check_command(script)
    try:
        parsed = list(segments(command))
    except ValueError:
        if STASH.search(command):
            block_stash()
        if "push" in command:
            block("the command could not be parsed.")
        return
    for _, tokens, _ in parsed:
        check_stash(tokens)
        for script in nested_scripts(tokens):
            check_command(script)
        arguments = push_arguments(tokens)
        if arguments is not None:
            check(arguments)


def main() -> None:
    payload = json.load(sys.stdin)
    check_command(payload.get("tool_input", {}).get("command", ""))


main()
