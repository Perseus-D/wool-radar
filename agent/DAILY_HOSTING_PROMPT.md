# 订阅制 AI 每日托管提示词（直接复制使用）

把下面这段提示词直接配置到你的订阅制 AI 定时任务（如 Antigravity `/schedule`、Claude Code 定时脚本、OpenClaw / Codex 定时任务）中，即可每天 0 API 费用自动运行：

```text
请进入本仓库根目录执行今日 WoolRadar（全网薅羊毛雷达）的订阅制 AI 托管更新：

1. 先运行 `python3 radar.py agent-pack` 抓取 24 个公开信源并生成 `data/agent_inbox.md`。
2. 阅读 `data/agent_inbox.md`，从中筛选出真正高价值、可立刻领取的新羊毛（AI/云额度、隐藏会员权益、免费游戏/软件限免、国内银行立减金与积分、数码国补与教育优惠）。严禁收录任何美国信用卡/美国银行开户奖励。
3. 如具备联网搜索能力，复核即将过期的条目是否已失效，并补充 1-2 条今天值得关注的隐性羊毛或辟谣。
4. 将新增或状态更新的条目保存为临时 JSON 并执行 `python3 radar.py ingest <json>` 合并进主库；同时更新 `data/ai_summary.json`（包含 generated_by、generated_at、headline 与 3-5 条精炼 bullets）。
5. 运行 `python3 radar.py run --mode agent --skip-collect` 与 `python3 -m unittest discover -s tests -v` 完成每日差分、日报和 `dist/index.html` 构建。
6. 若配置了 Git 远程推送权限，自动 commit 并 push `data/` 与 `dist/` 触发 GitHub Pages 更新，最后用简洁中文向我汇报今日最急、最值钱的 5 条变化。
```
