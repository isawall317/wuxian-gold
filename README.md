# 无限千金（WuxianGold）

[![ci](https://github.com/isawall317/wuxian-gold/actions/workflows/ci.yml/badge.svg)](https://github.com/isawall317/wuxian-gold/actions/workflows/ci.yml)

《魔兽世界：无限》国服 `D:\World of Warcraft\_forever_` 自研插件与行情/配方数据脚本。

协作流程（Issue 记 bug/需求 → 分支 → PR `Closes #n`）见 [CONTRIBUTING.md](CONTRIBUTING.md)，问题与需求请开 [Issues](https://github.com/isawall317/wuxian-gold/issues)，版本记录见 [CHANGELOG.md](CHANGELOG.md)。

## 目录

```
AddOns/
  WuxianCraft/   无限千金（0.9.5）—— 14 专业制造利润表、实时价、趋势、点击条目搜拍卖行并选中配方、小地图圆环金币按钮
  WuxianMarket/  无限行情（0.2.0）—— 全服行情浏览
  GoldRadar/     物价雷达（0.1.0）—— 拍卖行扫描
skills/
  wuxian-craft/  无限千金数据流水线：build_craft.py（生成 WuxianCraft_Data.lua）、fetch_turnover.py
  wuxian-market/ 行情同步：sync_market.py（咕咕交易所 / 千岛，生成 WuxianMarket_Data.lua）
tools/
  sync_addons.py 在仓库 AddOns/ 与游戏 Interface/AddOns 之间复制文件
  check_repo.py  静态检查（toc 文件齐全、Python 可编译、JSON 可解析；CI 同款）
```

`AddOns/` 里是插件本体（`.toc` + Lua + 生成的数据 Lua）；`skills/*/data/` 是脚本的输入/输出 JSON。
`skills/wuxian-market/data/pages_cache.json`、`*.bak`、`__pycache__/` 不入库。

## 游戏内工作流

1. 在仓库里改插件源码（`AddOns/<名字>/`）。
2. 同步到游戏目录：`python tools/sync_addons.py`（指定插件名可只同步一个；`--from-game` 反向拉取）。
3. 游戏内热加载：`load`（新增文件或改 `.toc` 需重启游戏）。
4. 验证（`try`/`snap`/`logs`）后提交。

## 数据脚本

```bash
# 行情：抓咕咕交易所行情台 + 千岛（有 429 限速，逐页补缓存）
python skills/wuxian-market/sync_market.py --max-pages 20
python skills/wuxian-market/sync_market.py --cache-only          # 只用缓存重建输出

# 无限千金：用 recipes.json + market.json + turnover_cache.json 生成数据 Lua
python skills/wuxian-craft/build_craft.py
# 咕咕 24h 成交活跃度（抓取较慢，有缓存）
python skills/wuxian-craft/fetch_turnover.py --max 100
```

两个脚本的 `--addons` 默认写向游戏目录 `D:\World of Warcraft\_forever_\Interface\AddOns`；
要从仓库跑并保持仓库为源，加 `--addons "<仓库路径>/AddOns"`，再 `python tools/sync_addons.py` 同步到游戏。
数据源细节见各 `SKILL.md`。
