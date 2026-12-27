# AGENTS.md — WoolRadar 订阅制 AI 托管指南

本仓库支持被任意订阅制 AI Coding Agent（Antigravity、Claude Code、Codex CLI、OpenClaw、Cursor Agent、Gemini CLI 等）直接接管，利用订阅额度实现 **0 额外 API 费用** 的每日全网羊毛精编与自动更新。

## 每日托管标准流程（4 步完成）

1. **采集并生成低 Token 任务包**：
   ```bash
   python3 radar.py agent-pack
   ```
   该命令会并发采集 24 个非美卡信源，并生成极简任务包 `data/agent_inbox.md`。

2. **阅读 `data/agent_inbox.md` 并核验补充**：
   - 从中筛选 2–5 条真正高价值、可立刻领取的新羊毛；
   - 如具备联网搜索能力，可顺手核验 `即将过期` 条目是否已失效，并补抓 1–2 条无 RSS 的隐性权益（如云/AI 会员联动、国内银行立减金、国补/教育优惠）；
   - **红线规则**：严禁收录任何美国信用卡 / 美国银行开户奖励。

3. **写入增量条目与今日 AI 总结**：
   - 将新羊毛/状态修正写成标准 JSON（结构见 `radar/schema.py`），执行：
     ```bash
     python3 radar.py ingest /tmp/today_perks.json
     ```
   - 将今日精编总结写入 `data/ai_summary.json`：
     ```json
     {
       "generated_by": "agent:subscription",
       "generated_at": "YYYY-MM-DD",
       "headline": "一句话总结今天最值得领的变化",
       "bullets": ["要点1", "要点2", "要点3"]
     }
     ```

4. **构建看板、运行测试并提交**：
   ```bash
   python3 radar.py run --mode agent --skip-collect
   python3 -m unittest discover -s tests -v
   ```
   如需自动发布到 GitHub Pages，提交 `data/` 与 `dist/` 并推送即可。
