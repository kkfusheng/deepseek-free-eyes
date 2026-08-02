---
name: deepseek-free-eyes
description: >
  给纯文本推理模型（DeepSeek 等）加"眼睛"的免费视觉路由技能（Agent-native）。
  当用户发送、粘贴或引用图片、截图、照片、图表、架构图、UI 截图、代码截图、数学题图片、
  扫描件、PDF 或文档，并要求描述、理解、推理、阅读、提取文字、OCR、解析图表或分析内容时使用
  （例如"看看这张图"、"识别图中文字"、"解析这个文档"、"这个 PDF 讲了什么"）。
  三条腿能力：视觉理解（智谱 GLM 系列，免费）、文档解析（MinerU，必装）、OCR（百度优先，Windows 本地兜底）。
  所有工具调用由统一入口 `vision` 完成，降级由代码自动执行（429/超时/空响应自动切换通道），
  不需要 Agent 自己记住降级顺序。所有结果输出标准化 JSON，把像素转成文本/结构化数据后交给主模型推理。
---

# Free Eyes — 免费视觉路由技能（Agent 使用手册）

本技能给纯文本模型加视觉。它**不替代主模型**，负责三件事：视觉任务识别、通道选择与自动降级、结果整理。
Agent 只需要知道一件事：**发图片/PDF → 调用 `vision` → 拿标准化 JSON 喂给主模型推理**。降级、缓存、统计全部由代码完成，Agent 不要自己拼通道。

## 1. 安装与自检（AI 部署协议，按顺序执行）

拿到本仓库链接后，Agent 按以下顺序部署，**每步都要验证，失败即修复，不要跳过**：

```
1. 检测 python3：无则按平台安装（Windows: winget install Python.Python.3.12；macOS: brew install python3；Linux: apt/python3 或 uv）。
2. 检测 node + npm：无则安装（MinerU 依赖）。Windows: winget install OpenJS.NodeJS.LTS；macOS/Linux: 官方安装包或 nvm。
3. 安装 mineru-open-api：npm install -g mineru-open-api。
   ⚠️ 已知坑：npm 全局 bin 目录可能不在 PATH（如 ~\.npm-global）。用 `npm prefix -g` 拿到目录并加入 PATH，再 `Get-Command mineru-open-api` 验证。
4. 检查环境变量 GLM_API_KEY：无则告知用户注册 https://open.bigmodel.cn/ 并粘贴 key（用户提供后继续，不要卡死）。
5. 运行自检：`vision self-test`。它会生成测试图片和测试 PDF，验证 GLM 识图 + MinerU 解析，输出各通道健康报告。
6. 向用户汇报：哪些通道可用、默认路由是什么。
```

**判定标准：第 5 步 self-test 全绿才算部署完成。**

## 2. 命令参考（唯一入口）

| 命令 | 用途 | 示例 |
|---|---|---|
| `vision <图片> "<问题>"` | 图片理解/推理（自动路由简单/复杂） | `vision shot.png "分析这个图表的趋势"` |
| `vision ocr <图片>` | 只要文字（百度优先，Windows 兜底） | `vision ocr receipt.jpg` |
| `vision doc <文件>` | PDF/文档解析（MinerU） | `vision doc paper.pdf` |
| `vision status` | 各通道健康度与可用状态 | `vision status` |
| `vision stats` | 命中率/降级率/成本统计 | `vision stats` |
| `vision self-test` | 部署自检（见第 1 节） | `vision self-test` |

通用参数：`--json` 输出原始 JSON（默认人类可读）；`--no-cache` 强制重跑；`--channel <名>` 手动指定通道（一般不手动）。

## 3. 路由决策（Agent 判断任务类型，代码负责通道选择）

按以下顺序判断输入属于哪一类：

1. **PDF / 论文 / 长文档 / 多页扫描 / 复杂表格** → `vision doc <文件>`（MinerU，整份结构化解析）。不要用视觉模型逐页喂图。
2. **图片 + 需要理解/推理**（描述、问答、图表、架构图、UI、代码、数学题、照片）→ `vision <图片> "<问题>"`。
   - 简单任务（描述、问答、提取要点）：默认 GLM-4V-Flash。
   - 复杂任务（多步骤推理、逻辑/数学、密集图表、截图细节、多元素交互）：代码自动升级到 Thinking 模型，Agent 不用管。
3. **图片 + 只要文字**（OCR、扫描件文字、票据、表格文字）→ `vision ocr <图片>`。
4. **无法判断** → 走图片理解，代码默认用更强模型兜底。

**Agent 行为约束：不要自己拼接多个脚本/通道。所有视觉能力只通过 `vision` 一个入口调用。**

## 4. 降级规则（代码自动执行，Agent 不参与）

通道池与健康度由代码维护（`~/.deepseek-free-eyes/channels.json`），按「优先级 × 健康度」排序自动选择：

- 视觉理解池：`glm-4v-flash`（默认）→ `glm-4.6v-flash`（强备）→ `glm-4.1v-thinking-flash`（复杂推理）→ `local`（Ollama，检测到才启用）。
- 文档解析池：`mineru flash` → `mineru extract`（需 MINERU_TOKEN）→ 降级 OCR 提取文本交回主模型。
- OCR 池：`baidu-ocr` → `windows-ocr`（离线）→ `mineru`。

代码内置规则（Agent 无需关心，但自检时要确认生效）：
- 429/401/超时/空响应 → 立即切下一通道，不做无谓重试；
- 429 后该通道冷却并指数退避（30s → 2min → 10min）；
- 连续 3 次失败 → 通道降权到底部，每 10 分钟探活，恢复后回到原优先级；
- OCR 结果乱码/置信度低 → 代码自动用 GLM 复看原图；
- 全部通道失败 → 返回明确错误与原因，请用户描述图片。

## 5. 缓存与成本

- 缓存目录 `~/.deepseek-free-eyes/cache/`，key = 图片 SHA256 + 规范化 prompt + 通道 + 模型；
- prompt 规范化（trim、压缩空白、全角转半角）提升命中率；
- 默认 TTL 7 天、上限 5000 条，超限按最近最少使用清理；
- 命中时返回 `cached: true` 与真实磁盘耗时（毫秒级），不是首次调用的延迟；
- 敏感图片可用 `--no-cache`。

## 6. 输出规范（所有命令统一）

```json
{
  "task_type": "image_reasoning | document_parsing | ocr",
  "result": "视觉分析内容（主模型只读这个字段）",
  "tool_used": "实际通道与模型，如 glm:glm-4v-flash",
  "confidence": "high | medium | low",
  "latency_ms": 1234,
  "degraded": false,
  "metadata": { "cache": "hit | miss", "attempts": ["glm-4v-flash", "glm-4.6v-flash"] }
}
```

- `--json` 输出完整 JSON；默认输出人类可读摘要（result + tool_used + 是否降级）。
- 向用户汇报时附带 `task_type`、`tool_used`、降级说明。

## 7. 配置（环境变量）

| 变量 | 用途 | 必需 |
|---|---|---|
| `GLM_API_KEY` | 智谱视觉理解（4V / 4.6V / Thinking 共用） | ✅ 必填 |
| `BAIDU_API_KEY` + `BAIDU_SECRET_KEY` | 百度 OCR | 可选（无则 Windows OCR 兜底） |
| `MINERU_TOKEN` | MinerU extract 模式（flash 免 token） | 可选 |
| `VISION_LOCAL_MODEL` | 本地 Ollama 模型名 | 可选（默认 qwen3-vl:4b） |

## 8. 边界与隐私

- 只处理静态图片与文档；视频/音频不支持；GIF 按首帧。
- 图片 >15MB 拒绝（提示先缩放或用 doc 通道）；MinerU flash 限 10MB/20 页。
- 云端通道会把图片发送到智谱/百度服务器；用户明确在意隐私时优先 `vision ocr`（Windows 离线）或 local 通道（Ollama），并主动告知。

## 9. 故障排查（Agent 自查顺序）

1. `vision status` 看通道健康度 → 是哪个通道挂了；
2. 429 → 代码已自动降级，无需处理；连续 429 检查 key 是否有效/额度；
3. self-test 某通道失败 → 按第 1 节对应步骤修复（PATH/key/网络）；
4. 主模型读不懂 result → 检查是否用了 `--json`（默认摘要可能被截断）。
