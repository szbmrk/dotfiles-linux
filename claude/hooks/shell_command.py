"""Splits a shell command into the simple commands it runs. Shared by the guards in this folder."""

import os
import re
import shlex

SEPARATOR_CHARS = set(";&|()\n")
SHELLS = {"bash", "sh", "zsh", "dash", "fish"}
COMPOUND = {"if", "then", "elif", "else", "for", "while", "until", "do", "case", "select", "function", "{", "!"}
OPENERS = {"if", "for", "while", "until", "case", "select", "function", "{"}
CLOSERS = {"fi", "done", "esac", "}"}
WRAPPERS = {
    "sudo", "doas", "env", "command", "builtin", "nice", "ionice", "nohup", "setsid", "time", "timeout", "stdbuf",
    "rtk", "exec", "heavy",
}  # fmt: skip
VALUE_FLAGS = {
    "sudo": {"-u", "-g", "-C", "-h"},
    "doas": {"-u", "-C"},
    "env": {"-u", "-C"},
    "nice": {"-n"},
    "ionice": {"-c", "-n"},
    "stdbuf": {"-i", "-o", "-e"},
    "timeout": {"-s", "-k", "--signal", "--kill-after"},
}
GIT_VALUE_FLAGS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n(.*?)^\s*\2\s*$", re.DOTALL | re.MULTILINE)
SHELL_START = re.compile(rf"(?:^|[;&|(\n])\s*(?:sudo\s+)?(?:\S*/)?(?:{'|'.join(SHELLS)})\b[^\n;|&]*$")
ASSIGNMENT_PREFIX = re.compile(r"[A-Za-z_]\w*\+?=")
REDIRECT = re.compile(r"\d*(?:<>|>>|>\||<<<|<<-?|[<>])(.*)", re.DOTALL)


def strip_comments(command: str) -> str:
    """shlex would treat the # in `a#b` as a comment too, hiding the rest of the line."""
    kept, quote, index = [], "", 0
    while index < len(command):
        char = command[index]
        if char == "\\" and quote != "'":
            kept.append(command[index : index + 2])
            index += 2
            continue
        if quote:
            quote = "" if char == quote else quote
        elif char in "'\"":
            quote = char
        elif char == "#" and (index == 0 or command[index - 1] in " \t\n;&|()"):
            while index < len(command) and command[index] != "\n":
                index += 1
            continue
        kept.append(char)
        index += 1
    return "".join(kept)


def segments(command: str):
    """Yields (separator before, tokens, separator after). Raises ValueError on unbalanced quotes."""
    command = HEREDOC.sub(r"<<\1\2\1", command).replace("\\\n", " ")
    command = strip_comments(command).replace("\n", "\n;\n")
    command = re.sub(r"\d*[<>]&(?:\d+|-)", " ", command).replace("&>", ">")
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|()\n")
    lexer.whitespace_split = True
    lexer.commenters = ""
    before, current = ";", []
    for token in lexer:
        if token and set(token) <= SEPARATOR_CHARS:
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


def strip_redirects(tokens):
    kept, index = [], 0
    while index < len(tokens):
        match = REDIRECT.fullmatch(tokens[index])
        if match:
            index += 1 if match[1] else 2
        else:
            kept.append(tokens[index])
            index += 1
    return kept


def strip_wrappers(tokens):
    """Drops keywords, assignments and wrapper commands in front of the command that really runs."""
    index = 0
    while index < len(tokens):
        name = os.path.basename(tokens[index])
        if tokens[index] in COMPOUND or ASSIGNMENT_PREFIX.match(tokens[index]):
            index += 1
        elif name in WRAPPERS:
            index += 1
            while index < len(tokens) and (
                tokens[index].startswith("-") or (name == "env" and ASSIGNMENT_PREFIX.match(tokens[index]))
            ):
                index += 2 if tokens[index] in VALUE_FLAGS.get(name, set()) else 1
            if name == "timeout" or (name == "rtk" and tokens[index : index + 1] == ["proxy"]):
                index += 1
        else:
            break
    return strip_redirects(tokens[index:])


def compound_depth(tokens) -> int:
    """Returns how many compound blocks these tokens open, negative when they close one."""
    depth = 0
    for token in tokens:
        if token not in COMPOUND | CLOSERS:
            break
        depth += (token in OPENERS) - (token in CLOSERS)
    return depth


def git_command(tokens):
    """Returns (subcommand, arguments) when the tokens run git, else None."""
    if not tokens or os.path.basename(tokens[0]) != "git":
        return None
    index = 1
    while index < len(tokens) and tokens[index].startswith("-"):
        index += 2 if tokens[index] in GIT_VALUE_FLAGS else 1
    return (tokens[index], tokens[index + 1 :]) if index < len(tokens) else None


def substitutions(token: str):
    start = token.find("$(")
    while start != -1:
        depth, end = 1, start + 2
        while end < len(token) and depth:
            depth += {"(": 1, ")": -1}.get(token[end], 0)
            end += 1
        yield token[start + 2 : end if depth else end - 1]
        start = token.find("$(", end)


def nested_scripts(tokens):
    """Returns the scripts this command hands to another shell or to a command substitution."""
    scripts = [script for token in tokens for script in substitutions(token)]
    command = strip_wrappers(tokens)
    name = os.path.basename(command[0]) if command else ""
    if name == "eval":
        scripts.append(" ".join(command[1:]))
    elif name in SHELLS:
        for flag, script in zip(command[1:], command[2:]):
            if re.fullmatch(r"-\w*c\w*|--command", flag):
                scripts.append(script)
                break
    return scripts


def heredoc_scripts(command: str):
    """Returns the heredoc bodies that a shell reads as its script."""
    return [match[3] for match in HEREDOC.finditer(command) if SHELL_START.search(command[: match.start()])]
