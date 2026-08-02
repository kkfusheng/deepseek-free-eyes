# deepseek-free-eyes

给纯文本推理模型（DeepSeek 等）加"眼睛"的免费视觉路由技能（Agent-native）。

- **免费**：智谱 GLM 系列免费视觉模型 + MinerU flash 免 token + 百度 OCR 免费额度 + Windows 离线 OCR
- **永不限流**：429/超时/空响应自动切换通道，指数退避冷却，连续失败自动降权探活
- **零第三方依赖**：核心引擎纯 Python 标准库，`uv tool install` 一条命令
- **Agent-native**：AI 拿到 GitHub 链接，读 `SKILL.md` 即可自动部署并自检

## 快速开始

```bash
uv tool install deepseek-free-eyes
export GLM_API_KEY=你的智谱key   # https://open.bigmodel.cn/ 免费注册
vision self-test                 # 自检
vision 图片.png "描述一下"       # 识图
vision --ocr 截图.png            # 只要文字
vision --doc 论文.pdf            # PDF 解析（MinerU）
vision stats                     # 命中率/降级率统计
```

详见 `SKILL.md`（Agent 使用手册）。
