#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gzh-auto-publish 微信后台发布脚本。

子命令：
  check                    验证 .env 配置与接口权限（token / 草稿 / 发布）
  upload <path>            上传单张图片到微信永久素材（封面用），输出 media_id 与 url
  draft                    处理排版 HTML：上传本地图片 -> 替换 URL -> 创建草稿
  list [--count N]         列出草稿箱草稿
  publish <media_id>       发布草稿（必须 --yes，且用户已明确确认）

仅依赖 requests。所有输出强制 UTF-8，Windows 控制台亦不会崩溃。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import unquote

try:
    import requests
except ImportError:  # pragma: no cover
    sys.stderr.write("缺少依赖 requests，请先执行：pip install requests\n")
    sys.exit(2)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


API_BASE = "https://api.weixin.qq.com/cgi-bin"
SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
TOKEN_CACHE = SKILL_ROOT / ".token_cache.json"
ALLOWED_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".gif"}

IMG_SRC_RE = re.compile(r'src\s*=\s*["\']([^"\']+)["\']', re.I)
HTTP_RE = re.compile(r"^https?://", re.I)
SKIP_SRC_RE = re.compile(r"^(data:|file://)", re.I)


class PublishError(RuntimeError):
    pass


def load_env(explicit_path: str | None = None) -> tuple[Path | None, dict[str, str]]:
    candidates: list[Path] = []
    if explicit_path:
        candidates.append(Path(explicit_path))
    env_path_var = os.environ.get("WECHAT_ENV_PATH")
    if env_path_var:
        candidates.append(Path(env_path_var))
    candidates += [SKILL_ROOT / ".env", Path.cwd() / ".env"]

    config: dict[str, str] = {}
    for candidate in candidates:
        if candidate.is_file():
            for raw_line in candidate.read_text(encoding="utf-8", errors="replace").splitlines():
                line = raw_line.strip().lstrip("\ufeff")
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                config[key.strip()] = value.strip().strip('"').strip("'")
            return candidate, config
    return None, config


def read_cached_token() -> str | None:
    try:
        data = json.loads(TOKEN_CACHE.read_text(encoding="utf-8"))
        if int(data.get("expires_at", 0)) > int(time.time()) + 60:
            token = data.get("access_token")
            if isinstance(token, str) and token:
                return token
    except (OSError, json.JSONDecodeError, ValueError):
        pass
    return None


def write_cached_token(token: str, expires_in: int) -> None:
    TOKEN_CACHE.write_text(
        json.dumps(
            {"access_token": token, "expires_at": int(time.time()) + max(int(expires_in) - 300, 60)},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def friendly_error(errcode: int, errmsg: str) -> str:
    tips = {
        40001: "AppSecret 错误或 access_token 无效，请核对 .env",
        40002: "凭证类型无效，请检查 WECHAT_APP_ID",
        40014: "access_token 无效或过期，将自动重试获取",
        40164: "IP 不在白名单，请到公众号后台「设置与开发→基本配置」加入本机出口 IP",
        41001: "缺少 access_token，请重试",
        45009: "接口调用频率超限，请稍后再试",
        48001: "该接口无权限：可能是账号类型/认证状态不满足（发布接口自 2025-07 起仅认证账号可用），可只创建草稿后手动后台发布",
        53503: "草稿未通过发布检查，请检查封面、标题、摘要与正文",
        87009: "草稿不存在或已被删除，请用 list 确认 media_id",
    }
    tip = tips.get(errcode, "")
    return f"微信 API 错误 {errcode}: {errmsg}" + (f"。{tip}" if tip else "")


def parse_response(response: requests.Response, action: str) -> dict:
    try:
        data = response.json()
    except json.JSONDecodeError:
        raise PublishError(f"{action}失败：微信返回非 JSON（HTTP {response.status_code}）")
    errcode = data.get("errcode")
    if errcode not in (None, 0):
        raise PublishError(friendly_error(int(errcode), str(data.get("errmsg", data))))
    return data


def get_access_token(config: dict[str, str]) -> str:
    cached = read_cached_token()
    if cached:
        return cached
    response = requests.get(
        f"{API_BASE}/token",
        params={"grant_type": "client_credential", "appid": config["WECHAT_APP_ID"], "secret": config["WECHAT_APP_SECRET"]},
        timeout=30,
    )
    data = parse_response(response, "获取 access_token")
    token = data.get("access_token")
    if not token:
        raise PublishError(f"获取 access_token 失败：{data}")
    write_cached_token(str(token), int(data.get("expires_in", 7200)))
    return str(token)


def api_post(config: dict[str, str], path: str, payload: dict) -> dict:
    token = get_access_token(config)
    response = requests.post(
        f"{API_BASE}/{path.lstrip('/')}",
        params={"access_token": token},
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        timeout=30,
    )
    try:
        return parse_response(response, path)
    except PublishError as exc:
        if "40001" in str(exc) or "40014" in str(exc):
            TOKEN_CACHE.unlink(missing_ok=True)
            token = get_access_token(config)
            response = requests.post(
                f"{API_BASE}/{path.lstrip('/')}",
                params={"access_token": token},
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json; charset=utf-8"},
                timeout=30,
            )
            return parse_response(response, path)
        raise


def api_upload(config: dict[str, str], path: str, file_path: Path) -> dict:
    token = get_access_token(config)
    with file_path.open("rb") as file_obj:
        response = requests.post(
            f"{API_BASE}/{path.lstrip('/')}",
            params={"access_token": token},
            files={"media": (file_path.name, file_obj)},
            timeout=120,
        )
    try:
        return parse_response(response, "上传素材")
    except PublishError as exc:
        if "40001" in str(exc) or "40014" in str(exc):
            TOKEN_CACHE.unlink(missing_ok=True)
            token = get_access_token(config)
            with file_path.open("rb") as file_obj:
                response = requests.post(
                    f"{API_BASE}/{path.lstrip('/')}",
                    params={"access_token": token},
                    files={"media": (file_path.name, file_obj)},
                    timeout=120,
                )
            return parse_response(response, "上传素材")
        raise


def upload_content_image(config: dict[str, str], file_path: Path) -> tuple[str, dict]:
    """上传正文图片。

    官方要求正文图片 URL 必须来自 media/uploadimg（仅 jpg/png、≤1MB，返回 url）。
    gif 或超 1MB 的图片退回永久素材库（material/add_material），其 URL 亦为微信 CDN，
    但兼容性略低，调用方需给出警告。
    """
    if file_path.suffix.lower() in {".jpg", ".jpeg", ".png"} and file_path.stat().st_size <= 1024 * 1024:
        data = api_upload(config, "media/uploadimg", file_path)
        url = str(data.get("url") or "")
        if not url:
            raise PublishError(f"上传 {file_path.name} 未返回 url：{data}")
        return url, data
    data = api_upload(config, "material/add_material?type=image", file_path)
    url = str(data.get("url") or "")
    if not url:
        raise PublishError(f"上传 {file_path.name} 未返回 url：{data}")
    return url, data


def require_config(explicit_path: str | None) -> tuple[Path | None, dict[str, str]]:
    env_path, config = load_env(explicit_path)
    if not env_path:
        raise PublishError("找不到 .env，请从 assets/.env.example 复制并填写 WECHAT_APP_ID / WECHAT_APP_SECRET")
    if not config.get("WECHAT_APP_ID") or not config.get("WECHAT_APP_SECRET"):
        raise PublishError(f"{env_path} 中 WECHAT_APP_ID / WECHAT_APP_SECRET 不能为空")
    return env_path, config


def cmd_check(args: argparse.Namespace) -> None:
    try:
        env_path, config = require_config(args.env)
    except PublishError as exc:
        print(json.dumps({"config_ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        sys.exit(1)

    result: dict = {"config_ok": True, "config_path": str(env_path), "token_ok": None, "draft_api": None, "publish_api": None}
    try:
        get_access_token(config)
        result["token_ok"] = True
    except PublishError as exc:
        result["token_ok"] = False
        result["token_error"] = str(exc)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        sys.exit(1)

    try:
        api_post(config, "draft/batchget", {"offset": 0, "count": 1, "no_content": 1})
        result["draft_api"] = "ok"
    except PublishError as exc:
        result["draft_api"] = f"denied: {exc}"

    try:
        api_post(config, "freepublish/batchget", {"offset": 0, "count": 1, "no_content": 1})
        result["publish_api"] = "ok"
    except PublishError as exc:
        result["publish_api"] = f"denied: {exc}"

    result["note"] = "发布接口自 2025-07 起仅认证账号（企业主体已认证）可用；无权限时仍可创建草稿，再手动后台发布。"
    print(json.dumps(result, ensure_ascii=False, indent=2))


def cmd_upload(args: argparse.Namespace) -> None:
    path = Path(args.path).expanduser().resolve()
    if not path.is_file():
        raise PublishError(f"图片文件不存在：{path}")
    if path.suffix.lower() not in ALLOWED_IMAGE_SUFFIXES:
        raise PublishError("仅支持 jpg/jpeg/png/gif 图片")
    _, config = require_config(args.env)
    data = api_upload(config, "material/add_material?type=image", path)
    data["local_path"] = str(path)
    print(json.dumps(data, ensure_ascii=False, indent=2))


def collect_local_images(html: str, base_dir: Path) -> tuple[list[tuple[str, Path]], list[str], list[str]]:
    """返回 (本地图片[(原始src, 文件路径)], 远程URL, 其它无法识别)。"""
    local: list[tuple[str, Path]] = []
    remote: list[str] = []
    other: list[str] = []
    seen: set[str] = set()
    for src in IMG_SRC_RE.findall(html):
        if src in seen:
            continue
        seen.add(src)
        if HTTP_RE.match(src):
            remote.append(src)
            continue
        if SKIP_SRC_RE.match(src):
            other.append(src)
            continue
        candidate = Path(unquote(src))
        candidates = [
            candidate if candidate.is_absolute() else base_dir / candidate,
            candidate if candidate.is_absolute() else Path.cwd() / candidate,
        ]
        found = next((item for item in candidates if item.is_file()), None)
        if found:
            local.append((src, found.resolve()))
        else:
            other.append(src)
    return local, remote, other


def cmd_draft(args: argparse.Namespace) -> None:
    if not args.title.strip():
        raise PublishError("标题不能为空：--title")
    content_file = Path(args.content_file).expanduser().resolve()
    if not content_file.is_file():
        raise PublishError(f"内容文件不存在：{content_file}")
    if content_file.suffix.lower() in {".md", ".markdown", ".txt"}:
        raise PublishError(
            f"{content_file.name} 是 Markdown/文本，请先按 SKILL.md 用 gzh-design 排版为 HTML 再调用本命令"
        )
    html = content_file.read_text(encoding="utf-8", errors="replace")

    local_images, remote_urls, other_srcs = collect_local_images(html, content_file.parent)
    for url in remote_urls:
        print(f"[warn] 远程图片不重新上传（微信可能拦截外链，建议改用本地图）：{url[:80]}", file=sys.stderr)
    for src in other_srcs:
        print(f"[warn] 无法识别的图片 src，保持原样：{src[:80]}", file=sys.stderr)

    # 封面
    if args.cover and args.cover_media_id:
        raise PublishError("--cover 与 --cover-media-id 只能二选一")
    thumb_media_id = args.cover_media_id or ""
    cover_upload: dict | None = None
    cover_path: Path | None = None
    if args.cover:
        cover_path = Path(args.cover).expanduser().resolve()
        if not cover_path.is_file():
            raise PublishError(f"封面文件不存在：{cover_path}")
        if cover_path.suffix.lower() not in ALLOWED_IMAGE_SUFFIXES:
            raise PublishError("封面仅支持 jpg/jpeg/png/gif")
        if args.dry_run:
            cover_upload = {"local_path": str(cover_path), "planned": "upload"}
    if not thumb_media_id and not args.cover:
        # 仅当既无 --cover 也无 --cover-media-id 时才报缺少封面
        if args.dry_run:
            thumb_media_id = "dry-run-cover-media-id"
        else:
            raise PublishError("缺少封面：请用 --cover <本地图> 或 --cover-media-id <media_id>")

    # 正文图片上传与替换
    uploads: list[dict] = []
    replacement: dict[str, str] = {}
    if args.dry_run:
        for original_src, file_path in local_images:
            uploads.append({"original_src": original_src, "local_path": str(file_path), "planned": "upload"})
    else:
        _, config = require_config(args.env)
        if args.cover:
            if cover_path is None:
                raise PublishError("封面路径无效")
            cover_upload = api_upload(config, "material/add_material?type=image", cover_path)
            thumb_media_id = str(cover_upload.get("media_id", ""))
        if not thumb_media_id:
            raise PublishError("缺少封面：请用 --cover <本地图> 或 --cover-media-id <media_id>")
        for original_src, file_path in local_images:
            url, data = upload_content_image(config, file_path)
            if file_path.suffix.lower() not in {".jpg", ".jpeg", ".png"} or file_path.stat().st_size > 1024 * 1024:
                print(f"[warn] {file_path.name} 非 jpg/png 或超 1MB，已改用素材库 URL，兼容性略低", file=sys.stderr)
            uploads.append({"original_src": original_src, "local_path": str(file_path), "media_id": data.get("media_id"), "url": url})
            replacement[original_src] = url

    final_html = html
    for original_src, url in replacement.items():
        final_html = final_html.replace(f'"{original_src}"', f'"{url}"').replace(f"'{original_src}'", f"'{url}'")

    content_chars = len(final_html)
    content_bytes = len(final_html.encode("utf-8"))
    warnings = []
    if content_chars > 20000:
        warnings.append(f"正文约 {content_chars} 字符，超过微信约 2 万字符限制，发布可能失败")
    if content_bytes > 1024 * 1024:
        warnings.append(f"正文约 {content_bytes / 1024 / 1024:.1f} MB，超过微信约 1MB 限制，发布可能失败")
    if len(args.title) > 32:
        warnings.append("标题超过官方限制 32 字，发布可能失败")
    if len(args.author) > 16:
        warnings.append("作者超过官方限制 16 字，发布可能失败")
    if len(args.digest) > 120:
        warnings.append("摘要超过官方限制 120 字，发布可能失败")

    # 评论开关：only_fans_can_comment 仅在 need_open_comment=1 时有意义
    if args.only_fans_comment:
        need_open_comment, only_fans_can_comment = 1, 1
    elif args.open_comment:
        need_open_comment, only_fans_can_comment = 1, 0
    else:
        need_open_comment, only_fans_can_comment = 0, 0

    article = {
        "title": args.title,
        "author": args.author or "",
        "digest": args.digest or "",
        "content": final_html,
        "thumb_media_id": thumb_media_id,
        "need_open_comment": need_open_comment,
        "only_fans_can_comment": only_fans_can_comment,
    }

    if args.dry_run:
        preview = final_html[:300] + ("……" if len(final_html) > 300 else "")
        print(
            json.dumps(
                {
                    "mode": "dry-run",
                    "uploads": uploads,
                    "cover": cover_upload,
                    "content_chars": content_chars,
                    "content_bytes": content_bytes,
                    "warnings": warnings,
                    "html_preview": preview,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    data = api_post(config, "draft/add", {"articles": [article]})
    result = {
        "draft_media_id": data.get("media_id"),
        "uploads": uploads,
        "cover_media_id": thumb_media_id,
        "warnings": warnings,
        "raw": data,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


def cmd_list(args: argparse.Namespace) -> None:
    _, config = require_config(args.env)
    data = api_post(config, "draft/batchget", {"offset": args.offset, "count": args.count, "no_content": 1})
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_publish(args: argparse.Namespace) -> None:
    if not args.yes:
        raise PublishError("发布是公开操作，请先获得用户明确确认，再加 --yes 执行")
    _, config = require_config(args.env)
    data = api_post(config, "freepublish/submit", {"media_id": args.media_id})
    print(json.dumps({"publish_id": data.get("publish_id"), "raw": data}, ensure_ascii=False, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="wechat_publish.py", description="gzh-auto-publish 微信后台发布脚本")
    parser.add_argument("--env", help=".env 文件路径（默认：仓库根目录或当前目录）")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("check", help="验证配置与接口权限")

    upload_p = sub.add_parser("upload", help="上传单张图片")
    upload_p.add_argument("path", help="图片路径")

    draft_p = sub.add_parser("draft", help="创建草稿（自动上传并替换图片）")
    draft_p.add_argument("--title", required=True)
    draft_p.add_argument("--content-file", required=True, help="gzh-design 排版后的 HTML 文件")
    draft_p.add_argument("--cover", help="封面本地图片路径")
    draft_p.add_argument("--cover-media-id", help="已有封面 media_id")
    draft_p.add_argument("--author", default="")
    draft_p.add_argument("--digest", default="")
    comment_group = draft_p.add_mutually_exclusive_group()
    comment_group.add_argument("--open-comment", action="store_true", help="开启评论（所有人可评论）")
    comment_group.add_argument("--only-fans-comment", action="store_true", help="开启评论且仅粉丝可评论")
    comment_group.add_argument("--no-comment", action="store_true", help="不开启评论（默认行为，兼容旧用法）")
    draft_p.add_argument("--dry-run", action="store_true", help="只预览上传清单与替换结果，不调用微信")

    list_p = sub.add_parser("list", help="列出草稿")
    list_p.add_argument("--offset", type=int, default=0)
    list_p.add_argument("--count", type=int, default=10)

    publish_p = sub.add_parser("publish", help="发布草稿")
    publish_p.add_argument("media_id")
    publish_p.add_argument("--yes", action="store_true", help="用户已明确确认后加此参数")

    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command == "check":
            cmd_check(args)
        elif args.command == "upload":
            cmd_upload(args)
        elif args.command == "draft":
            cmd_draft(args)
        elif args.command == "list":
            cmd_list(args)
        elif args.command == "publish":
            cmd_publish(args)
    except PublishError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
