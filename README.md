# deepseek-free-eyes

**给纯文本推理模型（DeepSeek 等）加"眼睛"的免费视觉路由技能 —— 免费，但永不限流。**

把图片、截图、PDF、扫描件变成文本/结构化数据交给 DeepSeek 推理。所有视觉 API 排队干活，谁限流自动换下一个；命中率、降级率全程可观测；核心引擎零第三方依赖。

> Agent-native：AI 拿到本仓库链接，读 `SKILL.md` 即可自动部署并自检，人只需要提供一个免费 API key。

## 特性

- **三条腿，缺一不可**
  - 视觉理解：智谱 GLM 系列免费模型（`glm-4v-flash` 稳定默认 / `glm-4.6v-flash` 强备 / `glm-4.1v-thinking-flash` 复杂推理）
  - 文档解析：MinerU（PDF/论文/扫描件 → 结构化 Markdown，表格/公式/多栏还原）
  - OCR：百度 OCR 免费额度优先 → Windows 离线 OCR 兜底
- **永不限流**：429/超时/空响应自动切换通道，429 指数退避冷却（30s→2min→10min），连续失败自动降权、定时探活恢复
- **一个入口**：`vision` 一个命令，不再是一堆脚本让你自己挑
- **零第三方依赖**：核心引擎纯 Python 标准库；`uv tool install` 一条命令安装
- **可观测性内置**：`vision stats` 输出命中率 / 降级率 / 各通道健康度 / 错误分布
- **跨平台**：Windows / macOS / Linux（Windows 离线 OCR 仅 Windows）

## 架构

```
用户 / AI Agent 发图片、截图、PDF
        │
        ▼
   vision <image> ["问题"]          ← 唯一入口
   vision ocr <image>              ← 只要文字
   vision doc <file>               ← PDF/文档解析
        │
        ▼
 ┌──────────────┐
 │  Router      │  任务分类 + 健康度排序（优先级 × 健康度）
 │  (router.py) │  429 指数退避 · 3 连败降权 · 10 分钟探活
 └──────┬───────┘
        │
   ┌────┴───────────────┬────────────────────┐
   ▼                    ▼                    ▼
 视觉理解池             OCR 池               文档池
 glm → glm-strong       baidu → windows      mineru flash
 → glm-thinking         → mineru             → mineru extract
 → local(Ollama)
        │
        ▼
 ┌──────────────┐   ┌──────────────┐   ┌──────────────┐
 │ Cache        │   │ Stats        │   │ Normalize    │
 │ 规范化 key    │   │ JSONL 事件     │   │ OCR 后处理    │
 │ TTL 7 天      │   │ 命中/降级/成本 │   │ 全角→半角      │
 │ LRU 5000 条   │   └──────────────┘   │ CJK 空格清理  │
 └──────────────┘                       └──────────────┘
        │
        ▼
 标准化 JSON → 交给主模型（DeepSeek）推理
```

## 安装

> **0→1 实测**：在"什么都没有"的干净 Ubuntu 24.04 容器（无 Python / 无 Node / 无 uv）里完整走一遍安装 + self-test，**总耗时 67 秒**（含全部下载），自检全绿。唯一的坑是容器缺 `xz-utils`（Linux 最小环境解压 Node 需要），已写入 `zero-test.sh` 验证脚本。

### 路径 A：AI 部署（推荐，零手动步骤）

把本仓库链接发给你的 AI（Codex / Claude Code 等），它会读 `SKILL.md` 自动完成：

1. 安装 Python（uv 自带运行时）与 Node.js
2. `npm install -g mineru-open-api`
3. 检查 `GLM_API_KEY`（没有就给你注册链接）
4. 运行 `vision self-test` 自检并汇报健康报告

### 路径 B：手动安装

```bash
# 1. 安装 uv（自带 Python 运行时，不用先装 Python）
#    Windows:  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
#    macOS:    curl -LsSf https://astral.sh/uv/install.sh | sh
#    Linux:    同上 install.sh

# 2. 安装本工具
uv tool install deepseek-free-eyes

# 3. 安装 MinerU CLI（文档解析）
npm install -g mineru-open-api

# 4. 配置 key（只需一个）
export GLM_API_KEY=你的智谱key      # Windows: $env:GLM_API_KEY = "..."

# 5. 自检
vision self-test
```

## 你需要提供什么？

**只需要一个免费 API key：`GLM_API_KEY`**（智谱开放平台注册即得，永久免费、无需绑卡）：

- 注册：https://open.bigmodel.cn/
- 在控制台「API Keys」页创建 key
- 配置：`export GLM_API_KEY=...`（或 Windows 用户环境变量）

其余全部可选：

| 变量 | 用途 | 必需 |
|---|---|---|
| `GLM_API_KEY` | 视觉理解（4V/4.6V/Thinking 共用） | ✅ 唯一必填 |
| `BAIDU_API_KEY` + `BAIDU_SECRET_KEY` | 百度 OCR（免费额度） | 可选 |
| `MINERU_TOKEN` | MinerU extract 模式（flash 免 token） | 可选 |
| `VISION_LOCAL_MODEL` | 本地 Ollama 模型 | 可选 |

## 快速开始

```bash
vision self-test                    # 自检：GLM 识图 + MinerU 解析 + OCR 通道
vision 图片.png "描述一下这张图"     # 识图（自动路由）
vision 截图.png "这个报错什么意思"   # 复杂任务自动升级 thinking
vision --ocr 票据.jpg               # 只要文字
vision --doc 论文.pdf               # PDF 解析（MinerU）
vision status                       # 各通道健康度
vision stats                        # 命中率/降级率统计
vision 图片.png "..." --json        # 原始 JSON 输出
```

## 降级策略（代码保证，Agent 无需记忆）

| 触发 | 行为 |
|---|---|
| 429 限流 | 立即切下一通道；该通道冷却，指数退避 30s → 2min → 10min |
| 连续 3 次失败 | 通道降权到底部，每 10 分钟探活一次，成功即恢复 |
| 401/403 | 记失败，不冷却（改 key 才有效） |
| 超时/5xx/空响应 | 切下一通道；短期冷却 15s |
| 全部失败 | 返回错误 + 尝试过哪些通道 |

## 与 ds-vision-skill 的对比

| 维度 | ds-vision-skill | deepseek-free-eyes |
|---|---|---|
| 降级 | 写在 SKILL.md，靠 Agent 自觉 | **代码自动执行** |
| 入口 | 7 个脚本自己挑 | **一个 `vision` 命令** |
| 依赖 | PowerShell / npm / 外部工具 | 核心纯 Python 标准库 |
| 可观测性 | 无（作者自己外挂面板） | 内置 `vision stats` |
| 安装 | 手动 Copy-Item 到 skills 目录 | `uv tool install` + AI 自动部署 |
| 平台 | Windows only | 跨平台 |

## 隐私

- 云端通道会把图片发送到智谱/百度服务器；
- 隐私敏感场景：`vision --ocr`（Windows 离线，不出网）或本地 Ollama 通道（需自行安装）；
- 缓存存在 `~/.deepseek-free-eyes/`，可 `--no-cache` 跳过。

## 常见问题

**Q：需要先装 Python 吗？** 不用。`uv` 自带 Python 运行时，一条命令装完工具+依赖+运行时。

**Q：MinerU 的 Node.js 是必需的吗？** 是（PDF/文档解析依赖它）。AI 部署会自动装；装完若 `mineru` 找不到，是因为 npm 全局 bin 不在 PATH，用 `npm prefix -g` 拿到目录加进 PATH 即可。

**Q：限流怎么办？** 什么都不用做，自动降级。`vision stats` 能看到降级次数和原因。

**Q：图片太大？** 超过 15MB 会拒绝；PDF/长文档用 `vision doc` 走 MinerU。

## 路线图

- [x] V1：智谱全家桶 + MinerU + OCR + 缓存 + 统计 + self-test
- [ ] 复杂任务关键词路由细化
- [ ] Qwen-VL / Gemini 免费层通道（provider 接口已预留）
- [ ] HTML 统计面板
- [ ] PyInstaller 免安装版（双击即用）

## License

MIT
