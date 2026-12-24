#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在仓库 AddOns/ 与游戏 Interface/AddOns 之间同步插件文件。

用法：
  python tools/sync_addons.py                 # 仓库 AddOns/* -> 游戏 AddOns
  python tools/sync_addons.py WuxianCraft     # 只同步指定插件
  python tools/sync_addons.py --from-game     # 游戏 AddOns -> 仓库 AddOns（把游戏里改的直接拉回仓库）
  python tools/sync_addons.py --game "<AddOns 路径>"
只复制 .toc/.lua/.xml 等插件文件，不复制 .bak 和 AGENTS.md/CLAUDE.md。
"""
import argparse
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ADDONS = os.path.normpath(os.path.join(HERE, "..", "AddOns"))
DEFAULT_GAME_ADDONS = r"D:\World of Warcraft\_forever_\Interface\AddOns"
SKIP_NAMES = {"AGENTS.md", "CLAUDE.md"}


def wanted(name):
    if name in SKIP_NAMES:
        return False
    low = name.lower()
    return low.endswith((".toc", ".lua", ".xml")) and not low.endswith(".bak")


def sync_dir(src, dst):
    copied = 0
    os.makedirs(dst, exist_ok=True)
    for name in sorted(os.listdir(src)):
        path = os.path.join(src, name)
        if not os.path.isfile(path) or not wanted(name):
            continue
        target = os.path.join(dst, name)
        if os.path.isfile(target):
            with open(path, "rb") as a, open(target, "rb") as b:
                if a.read() == b.read():
                    continue
        shutil.copy2(path, target)
        copied += 1
        print("  ->", target)
    return copied


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("names", nargs="*", help="插件文件夹名（默认全部）")
    ap.add_argument("--game", default=DEFAULT_GAME_ADDONS, help="游戏的 Interface/AddOns 路径")
    ap.add_argument("--from-game", action="store_true", help="从游戏目录拉回仓库（默认仓库 -> 游戏）")
    args = ap.parse_args()

    src_root, dst_root = (args.game, REPO_ADDONS) if args.from_game else (REPO_ADDONS, args.game)
    if not os.path.isdir(src_root):
        sys.exit("找不到源目录: " + src_root)
    names = args.names or sorted(
        d for d in os.listdir(src_root)
        if os.path.isdir(os.path.join(src_root, d))
        and any(wanted(f) for f in os.listdir(os.path.join(src_root, d)))
    )
    total = 0
    for name in names:
        src = os.path.join(src_root, name)
        dst = os.path.join(dst_root, name)
        if not os.path.isdir(src):
            sys.exit("找不到插件目录: " + src)
        print(name)
        total += sync_dir(src, dst)
    print("完成：更新 %d 个文件（%s -> %s）" % (total, src_root, dst_root))


if __name__ == "__main__":
    main()
