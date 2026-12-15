#!/usr/bin/env python3
"""Blocks force pushes, pushes to staging or main, and pushes that name no branch:
a bare `git push` follows the upstream, which can be origin/staging.
"""

import json
import re
import shlex
import sys

PROTECTED = {"main", "staging"}
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n.*?^\s*\2\s*$", re.DOTALL | re.MULTILINE)
SEPARATORS = {";", "&&", "||", "|", "&", "(", ")", "\n"}
FORCE_LONG = ("--force", "--force-with-lease", "--force-if-includes", "--mirror", "--all")
VALUE_OPTIONS = {"--repo", "-o", "--push-option", "--receive-pack", "--exec"}


def block(reason: str) -> None:
    print(f"Push blocked: {reason} Push a feature branch by name: git push -u origin <branch>.", file=sys.stderr)
    sys.exit(2)


def segments(command: str):
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|()\n")
    lexer.whitespace_split = True
    current = []
    for token in lexer:
        if token in SEPARATORS:
            if current:
                yield current
            current = []
        else:
            current.append(token)
    if current:
        yield current


def push_arguments(tokens):
    index = 0
    while index < len(tokens) and "=" in tokens[index] and not tokens[index].startswith("-"):
        index += 1
    if index < len(tokens) and tokens[index] == "rtk":
        index += 1
    if index >= len(tokens) or tokens[index] != "git":
        return None
    index += 1
    while index < len(tokens) and tokens[index].startswith("-"):
        index += 2 if tokens[index] in {"-C", "-c"} else 1
    if index >= len(tokens) or tokens[index] != "push":
        return None
    return tokens[index + 1 :]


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
        source, _, destination = refspec.partition(":")
        target = destination or source
        if target in {"HEAD", "@"}:
            block(f"`{refspec}` pushes whatever branch is checked out.")
        if target.removeprefix("refs/heads/") in PROTECTED:
            block(f"`{refspec}` targets a protected branch.")


def main() -> None:
    payload = json.load(sys.stdin)
    command = payload.get("tool_input", {}).get("command", "")
    command = HEREDOC.sub(r"<<\1\2\1", command).replace("\\\n", " ").replace("\n", ";")
    try:
        parsed = list(segments(command))
    except ValueError:
        if "push" in command:
            block("the command could not be parsed.")
        return
    for tokens in parsed:
        arguments = push_arguments(tokens)
        if arguments is not None:
            check(arguments)


main()
