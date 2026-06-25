#!/usr/bin/env python3
"""verify_done.py -- machine-check the done-criteria in a done.yaml file.

A task is "done" only when every criterion in done.yaml passes. This script
runs each check, prints a checklist with checkmark/cross and the real evidence
(command output / file path / grep match), and exits 0 ONLY if all pass.

Usage:
    python3 verify_done.py [--config PATH] [--quiet]
    python3 verify_done.py --help

The config defaults to ./done.yaml in the current working directory.

YAML parsing: done.yaml is intentionally a small, well-defined subset of YAML.
This script ships its own tiny stdlib parser for that subset (lists, dicts,
scalar strings/bools, quoted strings, comments, blank lines). It does NOT
require PyYAML and does NOT attempt to be a general YAML implementation.

Check forms (see done.yaml for full docs):
    {type: shell, command: "...", cwd: ".", env: {...}}
    {type: file_exists, path: "..."}
    {type: grep, pattern: "...", path: "...", negate: false, ignore: [...]}

Exit codes:
    0  every criterion passed
    1  one or more criteria failed
    2  config could not be read/parsed
    64 bad CLI usage
"""

import argparse
import os
import re
import subprocess
import sys


# --------------------------------------------------------------------------- #
# Tiny YAML-subset parser (stdlib only).
#
# Supports exactly what done.yaml uses:
#   - top-level `key: value` mappings
#   - nested mappings (indented)
#   - lists via `- ` items (mappings or scalars)
#   - scalar strings: bare words, "double quoted", 'single quoted'
#   - booleans: true/false (case-insensitive)
#   - comments starting with `#` (stripped, but not inside quotes)
#   - blank lines ignored
# No anchors, no flow collections, no multi-line strings. By design.
# --------------------------------------------------------------------------- #


class YAMLError(ValueError):
    """Raised when the tiny YAML parser hits something it cannot handle."""


def _strip_comment(line):
    """Strip a trailing `# comment`, respecting single/double quotes."""
    out = []
    quote = None
    i = 0
    while i < len(line):
        ch = line[i]
        if quote:
            out.append(ch)
            if ch == quote and (i == 0 or line[i - 1] != "\\"):
                quote = None
        elif ch in ("'", '"'):
            quote = ch
            out.append(ch)
        elif ch == "#":
            break
        else:
            out.append(ch)
        i += 1
    return "".join(out).rstrip()


def _parse_scalar(text):
    """Turn a raw YAML scalar string into a Python value."""
    text = text.strip()
    if text == "":
        return ""
    if (text[0] == '"' and text[-1] == '"') or (text[0] == "'" and text[-1] == "'"):
        # Strip surrounding quotes; handle simple backslash escapes for double.
        inner = text[1:-1]
        if text[0] == '"':
            inner = inner.encode("utf-8").decode("unicode_escape")
        return inner
    low = text.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low in ("null", "~", ""):
        return None
    # Try int, then fall back to the bare string.
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        pass
    return text


def _indent(line):
    """Return the number of leading spaces (tabs not allowed in this subset)."""
    return len(line) - len(line.lstrip(" "))


def _parse_block(lines, idx, indent):
    """Parse a block whose items are at >= `indent` spaces. Returns (value, idx)."""
    # Peek to decide list vs map vs scalar.
    while idx < len(lines) and lines[idx].strip() == "":
        idx += 1
    if idx >= len(lines):
        return None, idx
    first = lines[idx]
    cur_indent = _indent(first)
    if cur_indent < indent:
        return None, idx
    stripped = first.strip()
    if stripped.startswith("- "):
        return _parse_list(lines, idx, cur_indent)
    if ":" in stripped:
        return _parse_map(lines, idx, cur_indent)
    # Bare scalar block (single line).
    return _parse_scalar(stripped), idx + 1


def _parse_list(lines, idx, indent):
    out = []
    while idx < len(lines):
        line = lines[idx]
        if line.strip() == "":
            idx += 1
            continue
        li = _indent(line)
        if li < indent:
            break
        if li != indent:
            # Deeper line belongs to the previous item; handled below.
            break
        stripped = line.strip()
        if not stripped.startswith("- "):
            break
        rest = stripped[2:]
        # Item could be: a scalar, or the start of a mapping ("- key: val").
        if rest == "":
            # Value is on following indented lines.
            val, idx = _parse_block(lines, idx + 1, indent + 2)
            out.append(val)
            continue
        if ":" in rest and not (rest[0] in "\"'"):
            # Inline first key of a mapping item: rebuild as a map.
            # Reconstruct the item's content lines at indent+2.
            key, _, valpart = rest.partition(":")
            sub_lines = []
            if valpart.strip() == "":
                # nested block follows
                pass
            else:
                sub_lines.append(" " * (indent + 2) + key.strip() + ": " + valpart.strip())
            # Gather following deeper lines.
            j = idx + 1
            while j < len(lines):
                lj = lines[j]
                if lj.strip() == "":
                    j += 1
                    continue
                if _indent(lj) <= indent:
                    break
                sub_lines.append(lj)
                j += 1
            val, _ = _parse_map(sub_lines, 0, indent + 2)
            idx = j
            out.append(val)
        else:
            out.append(_parse_scalar(rest))
            idx += 1
    return out, idx


def _parse_map(lines, idx, indent):
    out = {}
    while idx < len(lines):
        line = lines[idx]
        if line.strip() == "":
            idx += 1
            continue
        li = _indent(line)
        if li < indent:
            break
        if li != indent:
            break
        stripped = line.strip()
        if stripped.startswith("- "):
            break
        if ":" not in stripped:
            raise YAMLError("expected 'key: value' at line %d: %r" % (idx + 1, line))
        key, _, valpart = stripped.partition(":")
        key = key.strip()
        valpart = valpart.strip()
        if valpart == "":
            val, idx = _parse_block(lines, idx + 1, indent + 2)
            out[key] = val
        else:
            out[key] = _parse_scalar(valpart)
            idx += 1
    return out, idx


def parse_yaml(text):
    """Parse the tiny YAML subset used by done.yaml into Python objects."""
    raw_lines = text.splitlines()
    lines = []
    for raw in raw_lines:
        # Document markers (not used here, but be safe).
        if raw.strip() in ("---", "..."):
            lines.append("")
            continue
        lines.append(_strip_comment(raw))
    # Drop leading blanks.
    idx = 0
    while idx < len(lines) and lines[idx].strip() == "":
        idx += 1
    if idx >= len(lines):
        return {}
    value, _ = _parse_block(lines, idx, 0)
    if not isinstance(value, dict):
        raise YAMLError("top-level of done.yaml must be a mapping")
    return value


# --------------------------------------------------------------------------- #
# Check execution.
# --------------------------------------------------------------------------- #


def _resolve(base_dir, path):
    """Resolve `path` relative to base_dir unless it is absolute."""
    if os.path.isabs(path):
        return path
    return os.path.normpath(os.path.join(base_dir, path))


def _run_shell(check, base_dir):
    cmd = check.get("command")
    if not isinstance(cmd, str) or not cmd.strip():
        return False, "shell check missing non-empty 'command'", ""
    cwd = check.get("cwd", ".")
    cwd = _resolve(base_dir, cwd)
    env = os.environ.copy()
    extra = check.get("env") or {}
    if isinstance(extra, dict):
        for k, v in extra.items():
            env[str(k)] = str(v)
    try:
        proc = subprocess.run(
            cmd, shell=True, cwd=cwd, env=env,
            capture_output=True, text=True,
        )
    except OSError as e:
        return False, "could not run command: %s" % e, ""
    evidence = (proc.stdout or "") + (proc.stderr or "")
    evidence = evidence.rstrip()
    return proc.returncode == 0, "exit %d" % proc.returncode, evidence


def _run_file_exists(check, base_dir):
    path = check.get("path")
    if not isinstance(path, str) or not path.strip():
        return False, "file_exists check missing 'path'", ""
    full = _resolve(base_dir, path)
    ok = os.path.exists(full)
    kind = "file" if os.path.isfile(full) else ("dir" if os.path.isdir(full) else "missing")
    return ok, "%s: %s" % (kind, full), full if ok else full


def _iter_files(root):
    """Yield regular file paths under root (recursive)."""
    if os.path.isfile(root):
        yield root
        return
    if not os.path.isdir(root):
        return
    for dirpath, dirnames, filenames in os.walk(root):
        for name in filenames:
            yield os.path.join(dirpath, name)


def _run_grep(check, base_dir):
    pattern = check.get("pattern")
    path = check.get("path")
    if not isinstance(pattern, str):
        return False, "grep check missing 'pattern'", ""
    if not isinstance(path, str) or not path.strip():
        return False, "grep check missing 'path'", ""
    negate = bool(check.get("negate", False))
    ignore = check.get("ignore") or []
    ignore_res = [re.compile(p) for p in ignore if isinstance(p, str)]
    full = _resolve(base_dir, path)
    regex = re.compile(pattern)
    matches = []  # list of (file, lineno, line)
    for fpath in _iter_files(full):
        rel = os.path.relpath(fpath, base_dir)
        if any(rx.search(fpath) or rx.search(rel) for rx in ignore_res):
            continue
        try:
            with open(fpath, "r", encoding="utf-8", errors="replace") as fh:
                for lineno, line in enumerate(fh, 1):
                    if regex.search(line):
                        matches.append((fpath, lineno, line.rstrip()))
        except OSError:
            # Skip unreadable files (e.g. special files).
            continue
    if negate:
        if matches:
            ev = "\n".join("%s:%d: %s" % (m[0], m[1], m[2]) for m in matches[:20])
            if len(matches) > 20:
                ev += "\n... (%d more matches)" % (len(matches) - 20)
            return False, "found %d forbidden match(es) for /%s/" % (len(matches), pattern), ev
        return True, "no matches for /%s/ (as required)" % pattern, ""
    if matches:
        ev = "\n".join("%s:%d: %s" % (m[0], m[1], m[2]) for m in matches[:20])
        if len(matches) > 20:
            ev += "\n... (%d more matches)" % (len(matches) - 20)
        return True, "%d match(es) for /%s/" % (len(matches), pattern), ev
    return False, "no matches for /%s/ in %s" % (pattern, full), ""


CHECK_RUNNERS = {
    "shell": _run_shell,
    "file_exists": _run_file_exists,
    "grep": _run_grep,
}


def run_criteria(criteria, base_dir):
    """Run every criterion; return list of dicts describing each result."""
    results = []
    for item in criteria:
        cid = item.get("id", "<no-id>")
        desc = item.get("description", "")
        check = item.get("check") or {}
        ctype = check.get("type")
        runner = CHECK_RUNNERS.get(ctype)
        if runner is None:
            results.append({
                "id": cid, "description": desc, "type": ctype,
                "ok": False, "summary": "unknown check type: %r" % ctype,
                "evidence": "",
            })
            continue
        ok, summary, evidence = runner(check, base_dir)
        results.append({
            "id": cid, "description": desc, "type": ctype,
            "ok": ok, "summary": summary, "evidence": evidence,
        })
    return results


# --------------------------------------------------------------------------- #
# Reporting.
# --------------------------------------------------------------------------- #


def _format(results, quiet):
    lines = []
    all_ok = True
    for r in results:
        mark = "[x]" if r["ok"] else "[ ]"
        all_ok = all_ok and r["ok"]
        lines.append("%s %s -- %s" % (mark, r["id"], r["description"]))
        lines.append("    type: %s | %s" % (r["type"], r["summary"]))
        if not quiet and r["evidence"]:
            for el in r["evidence"].splitlines():
                lines.append("    | " + el)
    lines.append("")
    if all_ok:
        lines.append("RESULT: ALL PASS -- done criteria satisfied.")
    else:
        fails = sum(1 for r in results if not r["ok"])
        lines.append("RESULT: %d/%d FAILED -- NOT done." % (fails, len(results)))
    return "\n".join(lines), all_ok


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="verify_done.py",
        description="Machine-check the done-criteria in a done.yaml file. "
                    "Exits 0 only if every criterion passes.",
    )
    p.add_argument("-c", "--config", default="done.yaml",
                   help="path to done.yaml (default: ./done.yaml)")
    p.add_argument("-q", "--quiet", action="store_true",
                   help="omit per-check evidence output")
    args = p.parse_args(argv)

    config_path = os.path.abspath(args.config)
    if not os.path.isfile(config_path):
        sys.stderr.write("verify_done.py: config not found: %s\n" % config_path)
        return 2
    try:
        with open(config_path, "r", encoding="utf-8") as fh:
            text = fh.read()
    except OSError as e:
        sys.stderr.write("verify_done.py: cannot read %s: %s\n" % (config_path, e))
        return 2

    try:
        doc = parse_yaml(text)
    except YAMLError as e:
        sys.stderr.write("verify_done.py: failed to parse %s: %s\n" % (config_path, e))
        return 2

    criteria = doc.get("criteria")
    if not isinstance(criteria, list):
        sys.stderr.write("verify_done.py: %s has no 'criteria' list\n" % config_path)
        return 2

    base_dir = os.path.dirname(config_path)
    results = run_criteria(criteria, base_dir)
    output, all_ok = _format(results, args.quiet)
    print(output)
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
