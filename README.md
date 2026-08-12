# gzh-auto-publish

微信公众号文章自动排版与发布流水线：把写好的 Markdown / HTML 文章自动排版为公众号样式，上传本地图片、创建草稿，经用户确认后一键发布。

排版部分复用 gzh-design 排版引擎（同为 Codex 技能，可另行开源）；发布部分由本仓库自带的 `scripts/wechat_publish.py` 完成，仅依赖 `requests`。

## 功能特性

- 自动扫描 HTML 中的**本地图片**，逐张上传为微信素材，并把 `src` 替换为微信 CDN URL
- 封面自动上传或直接传入已有 `media_id`
- 创建草稿时自动预警微信限制（正文 2 万字符 / 1MB、标题 32 字、作者 16 字、摘要 120 字）
- `check` 子命令自检 token、草稿接口、发布接口三项权限
- 发布走「用户明确确认」红线：脚本默认拒绝直接调用发布接口
- 强制 UTF-8 输出，Windows 控制台不乱码
- 支持 `--dry-run` 预览将上传的图片与替换结果，不实际调用微信

## 项目结构

```text
gzh-auto-publish/
├── SKILL.md                  # Codex 技能说明（工作流文档）
├── README.md
├── LICENSE                   # MIT
├── requirements.txt
├── assets/
│   └── .env.example          # 配置模板
├── references/
│   └── config.md             # 配置、接口权限与常见错误速查
├── agents/
│   └── openai.yaml           # Codex 技能注册元数据
└── scripts/
    └── wechat_publish.py     # 发布 CLI（仅依赖 requests）
```

## 环境要求

- Python 3.9+
- `requests`（`pip install -r requirements.txt`）
- 一个已认证的微信公众号（发布接口自 2025-07 起仅认证账号可用，详见 [references/config.md](references/config.md)）

> 排版功能需要 gzh-design 技能；如果只使用发布脚本，可以跳过。

## 快速开始

### 1. 配置凭证

复制模板并填写：

```bash
cp assets/.env.example .env
```

```env
WECHAT_APP_ID=你的AppID
WECHAT_APP_SECRET=你的AppSecret
```

凭证获取：公众号后台 → 设置与开发 → 基本配置。若本机出口 IP 不在白名单，调用会报 `40164`，请到后台加入白名单。

`.env` 已加入 `.gitignore`，**切勿提交到仓库**。token 缓存写入仓库根目录 `.token_cache.json`（同样被忽略）。

### 2. 自检配置与权限

```bash
python scripts/wechat_publish.py check
```

### 3. 创建草稿

先用 gzh-design 把文章排版为 HTML，然后：

```bash
python scripts/wechat_publish.py draft \
  --title "标题" \
  --content-file "排版后的.html" \
  --cover "封面.png" \
  --author "作者" \
  --digest "摘要"
```

建议先加 `--dry-run` 预览上传清单，确认无误再正式执行。

### 4. 发布（需用户明确确认）

把上一步输出的 `draft_media_id` 交用户到公众号后台「草稿箱」确认后，再执行：

```bash
python scripts/wechat_publish.py publish <draft_media_id> --yes
```

## 命令一览

| 命令 | 说明 |
|---|---|
| `check` | 验证 `.env` 与 token / 草稿 / 发布接口权限 |
| `upload <path>` | 上传单张图片到永久素材（封面用） |
| `draft` | 上传正文图片并创建草稿 |
| `list [--count N]` | 列出草稿箱草稿 |
| `publish <media_id> --yes` | 发布草稿（必须用户确认） |

`draft` 常用参数：

| 参数 | 说明 |
|---|---|
| `--title` | 标题，必填，≤32 字 |
| `--content-file` | 排版后的 HTML 文件，必填 |
| `--cover` / `--cover-media-id` | 封面本地图 / 已有 media_id，二选一 |
| `--author` / `--digest` | 作者（≤16 字）/ 摘要（≤120 字） |
| `--open-comment` | 开启评论（所有人可评论） |
| `--only-fans-comment` | 开启评论且仅粉丝可评论 |
| `--no-comment` | 不开启评论（默认，兼容旧用法） |
| `--dry-run` | 只预览上传清单与替换结果，不调用微信 |
| `--env <path>` | 指定 `.env` 路径 |

`.env` 查找顺序：`--env` 参数 > `WECHAT_ENV_PATH` 环境变量 > 仓库根目录 `.env` > 当前目录 `.env`。

## 安全说明

- 仓库不含任何真实凭证；`.env` 与 `.token_cache.json` 均被 `.gitignore` 排除
- 脚本不会在输出中打印 `WECHAT_APP_SECRET`
- 发布是公开操作，脚本强制要求 `--yes`，且应仅在用户明确确认后使用

## 已知限制

- 发布接口自 2025-07 起仅企业主体已认证账号可用；个人主体/未认证账号可创建草稿后手动发布
- 正文图片建议 jpg/png 且 ≤1MB；gif 或超 1MB 会退回永久素材 URL，兼容性略低
- 每次执行 `draft` 都会新建素材与草稿，重复执行会产生重复素材
- 远程图片 URL 原样保留，微信可能拦截外链，建议使用本地图

## 常见问题

常见错误码与排查见 [references/config.md](references/config.md)。

## License

[MIT](LICENSE)
