# 🐑 WoolRadar · 全网薅羊毛雷达（三模式开源版）

一个零外部依赖（纯 Python 3.12 标准库）的每日全网高价值羊毛监测、差分与交互式看板系统。  
聚焦 **AI/云开发者免费额度与算力、软件/游戏喜加一、国内银行立减金与积分、数码国补与教育优惠**（已剔除美国信用卡/美卡内容）。

内置 **24 个实测直连信源**（Epic 官方免费游戏 API、GamerPower 游戏与礼包 API、CheapShark Steam 史低、GitHub `free-for.dev`、`public-apis`、Google / Cloudflare / Hugging Face / GitHub / AWS / Supabase / Vercel 官方博客、Hacker News、Dev.to、Product Hunt、OzBargain 免费专区、V2EX、小众软件、少数派、IT之家、阮一峰周刊）。

---

## 三种运行模式（一份仓库全支持）

| 模式 | 命令行 | 费用 | 特点与适用场景 |
| :--- | :--- | :--- | :--- |
| **1. 纯 Python 零成本版（无 API / 无总结）** | `python3 radar.py run --mode python` | **¥0** | 不接任何大模型 API，零第三方包；靠多线程采集 24 源 + 规则引擎自动同步 Epic 官方限免 + 到期检测 + 每日快照 Diff + 生成单文件看板 `dist/index.html`。 |
| **2. 接入 LLM API 总结版** | `python3 radar.py run --mode api` | 按量极低（可接免费模型） | 支持任意 **OpenAI 兼容接口**（OpenRouter 免费模型、DeepSeek、硅基流动、火山引擎、OpenAI 等）；自动去水提炼新羊毛写入主库，并在看板顶部生成「今日 AI 精编简报」。未配 Key 时自动优雅降级为纯 Python 模式。 |
| **3. 订阅制 AI 托管版** | `python3 radar.py agent-pack` + `--mode agent` | **0 额外 API 费** | 专为 **Antigravity / Claude Code / Codex / OpenClaw** 等订阅制 AI 设计；仓库内置 `AGENTS.md`、`CLAUDE.md`、`skills/wool-radar-daily/SKILL.md` 与省 Token 任务包，直接用订阅额度每天托管更新与联网辟谣。 |

---

## 快速开始

### 模式 1：纯 Python 零成本运行（无需任何 Key）
```bash
python3 radar.py run --mode python
# 打开 dist/index.html 或启动本地预览：
python3 radar.py serve --port 8787
```

### 模式 2：接入 LLM API 自动总结（支持 OpenRouter 免费模型 / DeepSeek / OpenAI）
```bash
# 示例 A：使用 OpenRouter 免费模型（零成本）
export LLM_API_KEY="sk-or-v1-..."
export LLM_BASE_URL="https://openrouter.ai/api/v1"
export LLM_MODEL="google/gemma-4-31b-it:free"

# 示例 B：使用 DeepSeek / 硅基流动 / OpenAI
# export LLM_API_KEY="sk-..."
# export LLM_BASE_URL="https://api.deepseek.com/v1"
# export LLM_MODEL="deepseek-chat"

python3 radar.py run --mode api
```

**在 GitHub Actions 中自动开启 API 总结**：
1. 进入仓库 `Settings → Secrets and variables → Actions`；
2. 添加 `LLM_API_KEY`（可选再加 `LLM_BASE_URL` 和 `LLM_MODEL`）；
3. 每天定时任务 [`daily-radar.yml`](.github/workflows/daily-radar.yml) 检测到 Secret 就会自动走 `--mode api`，没配 Secret 则自动走纯 Python `--mode python` 并发布到 GitHub Pages！

### 模式 3：交给订阅制 AI 托管（Antigravity / Claude Code / Codex / OpenClaw）
1. 仓库已内置 [`AGENTS.md`](AGENTS.md)、[`CLAUDE.md`](CLAUDE.md) 与 [`skills/wool-radar-daily/SKILL.md`](skills/wool-radar-daily/SKILL.md)；
2. 直接复制 [`agent/DAILY_HOSTING_PROMPT.md`](agent/DAILY_HOSTING_PROMPT.md) 中的提示词给你的订阅制 AI 或设为定时任务；
3. AI 会执行 `python3 radar.py agent-pack` 生成低 Token 任务包 `data/agent_inbox.md`，提炼增量羊毛与 `data/ai_summary.json` 后运行 `python3 radar.py run --mode agent --skip-collect` 完成全套更新。

---

## 目录结构

```text
wool-radar/
├── radar.py                         # 统一 CLI（collect / summarize / agent-pack / ingest / diff / build / run / serve）
├── radar/
│   ├── schema.py                    # 数据模型与校验
│   ├── sources.py                   # 24 个实测直连的非美卡信源
│   ├── collectors.py                # 多线程并发采集器（含 Epic 官方 API）
│   ├── llm_summarizer.py            # 零依赖 OpenAI 兼容总结与提炼模块
│   ├── engine.py                    # 去重、每日差分、纯 Python 规则同步与低 Token 打包
│   └── builder.py                   # 编译零依赖单文件看板 dist/index.html
├── web/                             # 双栏高直观度前端源码（无框架、Vanilla HTML/CSS/JS）
├── agent/DAILY_HOSTING_PROMPT.md    # 订阅制 AI 托管一键提示词
├── skills/wool-radar-daily/SKILL.md # 通用 Agent Skill
├── AGENTS.md / CLAUDE.md            # 订阅制 AI 接管规范
├── .github/workflows/daily-radar.yml# 双模自动更新 + GitHub Pages 自动部署
└── tests/test_engine.py             # 单元测试
```
