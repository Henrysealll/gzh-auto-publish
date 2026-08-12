# 更新日志

## v1.1.0（2026-08-12，开源整理）

- 修复评论开关语义：`--no-comment` 现在表示「不开启评论」；
  新增 `--only-fans-comment`（开启评论且仅粉丝可评论）。
- 支持 `WECHAT_ENV_PATH` 环境变量指定 `.env` 路径，与文档保持一致。
- 增加空标题校验，避免创建无标题草稿。
- 跳过 `data:` / `file://` 形式的图片 src，不再误报「无法识别」。
- 处理 `.env` 文件可能的 UTF-8 BOM。
- 新增 README、MIT License、requirements.txt，完善开源说明。

## v1.0.0（初始版本）

- 支持 check / upload / draft / list / publish 五个子命令。
- 自动上传正文本地图片并替换为微信 CDN URL。
- 发布前必须用户明确确认并加 `--yes`。
