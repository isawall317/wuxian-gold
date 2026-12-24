# 协作与发布流程（无限千金 / WuxianGold）

目标：`main` 始终是可安装、经验证的稳定版；所有新特性、修复、数据/脚本改动都走 **Issue → 分支 → PR → 合入（Closes #n）**。

## Issue 驱动流程

- 先记 Issue 再做：bug 用 `.github/ISSUE_TEMPLATE/bug_report.md`，新特性/需求用 `feature_request.md`；一条 Issue 对应一个可交付的改动（一个 PR 关闭一个 Issue）。
- Issue 里写清现象/期望效果、验收方式、**游戏内验证要求**；能复现的先在游戏里确认。
- 分支从最新 `main` 切，起名 `feat/<短名>`、`fix/<短名>`、`chore/<短名>`；也可在 Issue 页面用 Create a branch 关联。
- PR 描述里写 `Closes #<issue 号>`（多个用逗号分隔）；PR 合并后 GitHub 会自动关闭对应 Issue。
- 纯数据刷新（`chore/data-YYYY-MM-DD`）如无 bug/需求可不单独开 Issue，但 PR 里仍要写数据时间与来源。

## 分支约定

- `main`：稳定基线，不直接推送（建议在 GitHub 仓库设置里给 `main` 开 Branch protection：Require PR before merging、Require status checks `ci`）。每次达到可交付状态打一个 `stable-YYYY-MM-DD` 标签。
- 工作分支从最新 `main` 切出，命名：
  - `feat/<短名>` 新特性（新界面/新自动化/新数据）
  - `fix/<短名>` 缺陷修复
  - `chore/<短名>` 流程、构建、文档、数据刷新
- 分支内小步提交；合并用 **Squash merge**，合并后删除远端分支。

## 一次 PR 的标准流程

```bash
git switch main && git pull --ff-only
git switch -c feat/<短名>

# 0) 先在 GitHub 建 Issue（或本地记下编号）
# 1) 改代码（插件源码在 AddOns/<插件名>/，数据脚本在 skills/）
# 2) 本地静态检查
python tools/check_repo.py
# 3) 同步到游戏并在游戏里验证（见 README）
python tools/sync_addons.py [插件名]
#    游戏内：check / load → try / snap（按需）→ 读 logs / errors

git add <改动文件>
git commit -m "feat(<范围>): <一句话>"
git push -u origin feat/<短名>
gh pr create --base main --fill
# PR 描述按 .github/PULL_REQUEST_TEMPLATE.md 填全：改了什么、Closes #n、游戏内验证结果、未验证项、回滚
```

- PR 检查通过（CI `check_repo.py` 通过）且游戏内验证结果写清楚后再合并：
  `gh pr merge <PR 号> --squash --delete-branch`
- 合并后本地：`git switch main && git pull --ff-only && git fetch -p`。

## 验证与诚实标注

- 没在游戏里实测过的行为，PR 里必须写明「未验证 / 需玩家做什么」；不要写成已验证。
- 插件内验证命令与结果（`load` 0 错误、`try` 返回、`snap`/`logs` 证据）写进 PR 正文。
- 插件里不放账号、密钥；不提交 `*.bak`、`__pycache__`、`skills/wuxian-market/data/pages_cache.json`。
- 不替玩家点确认、不绕过工坊拦截；不用 `run`/`try` 发聊天、邮件、交易或邀请。

## 稳定基线

- 达到可交付状态时打标签并推送：
  ```bash
  git switch main && git pull --ff-only
  git tag -a stable-YYYY-MM-DD -m "stable: <摘要>"
  git push origin stable-YYYY-MM-DD
  ```
- 需要回退时用 `git revert` 开一个 `fix/` 分支走 PR，不改写 `main` 历史。

## 数据刷新

- 行情/配方数据更新（`build_craft.py`、`sync_market.py`、`fetch_turnover.py`）可以作为 `chore/data-YYYY-MM-DD` 分支进 PR；PR 里写明数据时间与来源。
