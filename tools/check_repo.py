#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Static checks for this repo (CI and local). No game or network needed.

Checks:
  - every AddOns/<Addon>/<Addon>.toc exists, has Interface / Version / SavedVariables,
    and every file it lists exists and is non-empty
  - addon Lua files are readable UTF-8 and non-empty
  - Python files under tools/ and skills/ compile
  - JSON files under skills/*/data/ parse
Exit code 0 only when there are no errors.
"""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
ADDONS = os.path.join(ROOT, "AddOns")

errors = []


def err(msg):
    errors.append(msg)


def check_toc(addon_dir):
    name = os.path.basename(addon_dir)
    toc = os.path.join(addon_dir, name + ".toc")
    if not os.path.isfile(toc):
        err("missing toc: " + os.path.relpath(toc, ROOT))
        return
    meta = {}
    files = []
    with io.open(toc, "r", encoding="utf-8-sig") as f:
        for raw in f:
            line = raw.strip()
            if not line:
                continue
            if line.startswith("##"):
                body = line[2:].strip()
                if ":" in body:
                    k, v = body.split(":", 1)
                    meta[k.strip()] = v.strip()
                continue
            if line.startswith("#"):
                continue
            files.append(line)
    for key in ("Interface", "Version", "SavedVariables"):
        if not meta.get(key):
            err("%s: missing toc field ## %s" % (name, key))
    if meta.get("Interface") and not meta["Interface"].split()[0].isdigit():
        err("%s: bad Interface: %s" % (name, meta["Interface"]))
    if not files:
        err("%s: toc lists no files" % name)
    for rel in files:
        path = os.path.join(addon_dir, rel.replace("\\", os.sep))
        if not os.path.isfile(path):
            err("%s: toc lists missing file %s" % (name, rel))
        elif os.path.getsize(path) == 0:
            err("%s: toc file is empty %s" % (name, rel))
    for fn in os.listdir(addon_dir):
        if fn.lower().endswith(".lua"):
            path = os.path.join(addon_dir, fn)
            if os.path.getsize(path) == 0:
                err("%s: empty lua file %s" % (name, fn))
            else:
                try:
                    with io.open(path, "r", encoding="utf-8-sig") as f:
                        f.read()
                except UnicodeDecodeError as e:
                    err("%s: %s is not UTF-8: %s" % (name, fn, e))


def check_python():
    for base in ("tools", "skills"):
        root = os.path.join(ROOT, base)
        if not os.path.isdir(root):
            err("missing folder: " + base)
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d != "__pycache__"]
            for fn in filenames:
                if not fn.endswith(".py"):
                    continue
                path = os.path.join(dirpath, fn)
                try:
                    with io.open(path, "r", encoding="utf-8-sig") as f:
                        src = f.read()
                    compile(src, path, "exec")
                except (SyntaxError, UnicodeDecodeError) as e:
                    err("python: %s: %s" % (os.path.relpath(path, ROOT), e))


def check_json():
    root = os.path.join(ROOT, "skills")
    if not os.path.isdir(root):
        return
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        if os.path.basename(dirpath) != "data":
            continue
        for fn in filenames:
            if not fn.endswith(".json"):
                continue
            path = os.path.join(dirpath, fn)
            try:
                with io.open(path, "r", encoding="utf-8") as f:
                    json.load(f)
            except (ValueError, UnicodeDecodeError) as e:
                err("json: %s: %s" % (os.path.relpath(path, ROOT), e))


def main():
    if not os.path.isdir(ADDONS):
        err("missing AddOns folder")
    else:
        for name in sorted(os.listdir(ADDONS)):
            d = os.path.join(ADDONS, name)
            if os.path.isdir(d):
                check_toc(d)
    check_python()
    check_json()
    if errors:
        print("check_repo: %d error(s)" % len(errors))
        for e in errors:
            print("  - " + e)
        return 1
    print("check_repo: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
