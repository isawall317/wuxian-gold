# 更新记录

## 2026-12-24 · 初始稳定基线

- **WuxianCraft 0.9.3（制造利润）**：14 专业 2301 条配方 × 2699 物品的制造利润表；实时价（无限副本手册扫描 / 拍卖行搜索捕获 / Auctionator 兜底）与最近 11 次趋势；咕咕活跃度/日利潜、筛选、悬停卡片；点击条目在拍卖行搜索产物（Auctionator 精确搜索优先，退回原生搜索栏）并打开专业面板选中配方。
- **WuxianMarket 0.2.0（无限行情）**：全服行情浏览与数据同步（咕咕交易所 / 千岛，`skills/wuxian-market/sync_market.py`）。
- **GoldRadar 0.1.0（物价雷达）**：关注清单扫描；修复 `GetBrowseResults()` 条目需取 `itemKey` 再查 `GetItemKeyInfo`。
- 仓库：`AddOns/` 插件源码 + `skills/` 数据脚本与数据 + `tools/sync_addons.py`（仓库 ↔ 游戏目录同步）、`tools/check_repo.py`（静态检查）；加入 `CONTRIBUTING.md`、PR 模板与 CI。
