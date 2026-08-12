---
name: gzh-auto-publish
description: 将用户已写好的中文文章（Markdown 或已排版 HTML + 本地图片）自动排版为公众号样式并完成微信后台发布流水线：复用 gzh-design 主题排版、自动上传本地图片为微信素材、创建草稿箱草稿、用户确认后调用发布接口。用于：(1) 用户说「排版并发布 / 创建草稿 / 发到公众号 / 一键发布」；(2) 用户提供 md/html 文章和本地图片，要求自动完成排版+发布；(3) 需要把 gzh-design 排版结果自动上传发布。排版部分依赖 gzh-design skill，发布部分由本 skill 自带脚本完成。
---

# 公众号自动排版与发布

把用户写好的文章自动走完「排版 → 上传图片 → 建草稿 → 确认后发布」全流程。排版严格复用 gzh-design 的组件库与流程，发布用本 skill 的 `scripts/wechat_publish.py`（仅依赖 `requests`）。

## 依赖

- **gzh-design skill**（排版引擎，必装）：按顺序查找 `$CODEX_HOME/skills/gzh-design/SKILL.md`、`~/.codex/skills/gzh-design/SKILL.md`、本 skill 同级 `gzh-design/SKILL.md`。找不到就停止，请用户先安装 gzh-design。
- **Python 3.9+ 与 requests**：缺 requests 时 `pip install requests` 或 `pip install -r requirements.txt`。
- **公众号开发者凭证**：仓库根目录 `.env`（从 `assets/.env.example` 复制），首次使用先跑 `check`。

## 全流程

### 1. 排版（复用 gzh-design）

先完整读取 gzh-design 的 SKILL.md，再严格按其工作流执行，不跳步：

1. 输入归一化：Markdown 直接进入第 2 步；docx/pdf/纯文本先按 gzh-design 规则归一化。
2. 选主题：用户指定就用；未指定则走全自动推荐——按 gzh-design theme-index 的题材契合表自选一套并直接采用，交付时说明选择理由。
3. 读所选主题组件库 + `common-components.md`，解析结构、按配方装配 HTML。
4. 生成干净正文 HTML 后，必须运行 gzh-design 的校验脚本至 ERROR=0、WARNING=0。
5. 用 gzh-design 的 `wrap_preview.py` 生成预览页，供用户人工校对。

产物记录两个路径：干净正文 HTML、预览页。

### 2. 配置检查（首次使用）

```bash
<仓库根目录>/scripts/wechat_publish.py check
```

脚本输出 token 是否有效、草稿接口权限、发布接口权限。常见问题按提示处理：

- 找不到 `.env` → 从 `assets/.env.example` 复制并填写。
- 40164 无效 IP → 去公众号后台「设置与开发 → 基本配置」把本机出口 IP 加入白名单。
- 发布接口无权限 → 见 `references/config.md` 的账号权限说明，可只到「建草稿」再手动后台发布。

### 3. 创建草稿（自动上传图片）

```bash
<仓库根目录>/scripts/wechat_publish.py draft \
  --title "标题" \
  --content-file "排版后的.html" \
  --cover "封面.png" \
  --author "作者" \
  --digest "摘要"
```

- 脚本自动扫描 HTML 中所有**本地图片**，逐张上传到微信永久素材，并把 `src` 替换为微信 CDN URL；远程 URL 原样保留并警告。
- 封面必填：`--cover <本地图>`（自动上传）或 `--cover-media-id <已有 media_id>`。
- 先加 `--dry-run` 预览「将上传哪些图片、替换后的内容摘要」，确认无误再正式执行；用户要求全自动时可直接正式执行并回报结果。
- 微信限制：正文少于 2 万字符 / 1MB、标题 ≤32 字、作者 ≤16 字、摘要 ≤120 字，超限脚本会警告或报错；正文图片建议 jpg/png 且 ≤1MB（gif 兼容性略低，见 `references/config.md`）。

### 4. 用户确认后发布（红线）

把草稿 media_id 告诉用户，请其在公众号后台「草稿箱」查看。**用户明确同意后**才执行：

```bash
<仓库根目录>/scripts/wechat_publish.py publish <draft_media_id> --yes
```

没有用户明确确认，绝不调用发布接口。

## 交付

报告以下内容，不输出 `.env` 密钥：

- 排版主题与校验结论（ERROR/WARNING 数）
- 上传图片数量与预览页路径
- 草稿 media_id、后台草稿箱位置
- 发布结果（publish_id）或「等待用户确认」

## 注意事项

- Windows 下建议先 `$env:PYTHONUTF8="1"`；脚本内部也已强制 UTF-8 输出，双保险。
- 图片必须上传后才能进草稿正文；本地路径直接进草稿会是裂图。
- 发布接口自 2025-07 起对个人主体/未认证账号不可用，详见 `references/config.md`。
- 常见错误码与排查：见 `references/config.md`。
- `.env` 与 `.token_cache.json` 切勿提交到版本控制。
