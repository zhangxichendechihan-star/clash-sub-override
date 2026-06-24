from __future__ import annotations

import argparse
import json
import os
import re
import ssl
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Iterable

import yaml


DEFAULT_USER_AGENT = "clash-sub-override/1.0 (Mihomo)"
MAX_SOURCE_BYTES = 50 * 1024 * 1024


class AppError(Exception):
    """An expected error that can be shown without a traceback."""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="clash-sub-override",
        description=(
            "读取 Clash/Mihomo config.yaml 订阅并生成 JavaScript 覆写脚本，"
            "将其中的节点追加到指定策略组。"
        ),
    )
    parser.add_argument(
        "-s",
        "--source",
        help="订阅 URL 或本地 config.yaml；也可使用 CLASH_SUBSCRIPTION_URL 环境变量",
    )
    parser.add_argument(
        "-o",
        "--output",
        default="override.js",
        help="输出脚本路径（默认：override.js；使用 - 输出到标准输出）",
    )
    parser.add_argument(
        "-g",
        "--group",
        default="🚀 节点选择",
        help="要追加节点的目标策略组名称（默认：🚀 节点选择）",
    )
    parser.add_argument(
        "--prefix",
        default="",
        help="给导入节点名增加前缀，可避免与目标机场节点重名",
    )
    parser.add_argument("--include", help="仅保留名称匹配此正则表达式的节点")
    parser.add_argument("--exclude", help="排除名称匹配此正则表达式的节点")
    parser.add_argument(
        "--timeout",
        type=float,
        default=30,
        help="下载超时秒数（默认：30）",
    )
    parser.add_argument(
        "--user-agent",
        default=DEFAULT_USER_AGENT,
        help="下载订阅时使用的 User-Agent",
    )
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="跳过 HTTPS 证书校验（不推荐）",
    )
    return parser


def compile_pattern(value: str | None, option: str) -> re.Pattern[str] | None:
    if value is None:
        return None
    try:
        return re.compile(value)
    except re.error as exc:
        raise AppError(f"{option} 正则表达式无效：{exc}") from exc


def read_source(
    source: str, *, timeout: float, user_agent: str, insecure: bool
) -> bytes:
    parsed = urllib.parse.urlparse(source)
    if parsed.scheme in ("http", "https"):
        request = urllib.request.Request(
            source,
            headers={
                "User-Agent": user_agent,
                "Accept": "application/yaml,text/yaml,text/plain,*/*",
                "Accept-Encoding": "identity",
            },
        )
        context = ssl._create_unverified_context() if insecure else None
        try:
            with urllib.request.urlopen(
                request, timeout=timeout, context=context
            ) as response:
                content = response.read(MAX_SOURCE_BYTES + 1)
                if len(content) > MAX_SOURCE_BYTES:
                    raise AppError("订阅内容超过 50 MiB 安全限制")
                return content
        except urllib.error.HTTPError as exc:
            raise AppError(f"下载订阅失败：HTTP {exc.code} {exc.reason}") from exc
        except urllib.error.URLError as exc:
            raise AppError(f"下载订阅失败：{exc.reason}") from exc
        except TimeoutError as exc:
            raise AppError(f"下载订阅超时（{timeout:g} 秒）") from exc

    if parsed.scheme == "file":
        path = Path(urllib.request.url2pathname(parsed.path))
    elif parsed.scheme:
        raise AppError(f"不支持的订阅地址协议：{parsed.scheme}")
    else:
        path = Path(source).expanduser()

    try:
        if path.stat().st_size > MAX_SOURCE_BYTES:
            raise AppError("订阅文件超过 50 MiB 安全限制")
        return path.read_bytes()
    except OSError as exc:
        raise AppError(f"读取订阅文件失败：{exc}") from exc


def parse_proxies(raw: bytes) -> list[dict[str, Any]]:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AppError("订阅内容不是 UTF-8 编码的 config.yaml") from exc

    try:
        document = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise AppError(f"订阅 YAML 解析失败：{exc}") from exc

    if not isinstance(document, dict):
        raise AppError("订阅根节点不是 YAML 对象")
    proxies = document.get("proxies")
    if not isinstance(proxies, list):
        raise AppError("订阅中没有有效的 proxies 列表；请确认链接返回的是 Clash config.yaml")

    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, proxy in enumerate(proxies, start=1):
        if not isinstance(proxy, dict):
            raise AppError(f"proxies 第 {index} 项不是对象")
        name = proxy.get("name")
        if not isinstance(name, str) or not name.strip():
            raise AppError(f"proxies 第 {index} 项缺少有效的 name")
        if name in seen:
            raise AppError(f"订阅中存在重名节点：{name}")
        seen.add(name)
        result.append(dict(proxy))

    if not result:
        raise AppError("订阅的 proxies 列表为空")
    return result


def select_and_rename(
    proxies: Iterable[dict[str, Any]],
    *,
    prefix: str,
    include: re.Pattern[str] | None,
    exclude: re.Pattern[str] | None,
) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    final_names: set[str] = set()
    for original in proxies:
        original_name = original["name"]
        if include and not include.search(original_name):
            continue
        if exclude and exclude.search(original_name):
            continue

        proxy = dict(original)
        final_name = f"{prefix}{original_name}"
        if final_name in final_names:
            raise AppError(f"增加前缀后出现重名节点：{final_name}")
        final_names.add(final_name)
        proxy["name"] = final_name
        selected.append(proxy)

    if not selected:
        raise AppError("筛选后没有可导入的节点")
    return selected


def render_script(proxies: list[dict[str, Any]], group: str) -> str:
    try:
        proxies_json = json.dumps(
            proxies, ensure_ascii=False, indent=2, separators=(",", ": ")
        )
        group_json = json.dumps(group, ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        raise AppError(f"节点中包含无法写入覆写脚本的数据：{exc}") from exc

    return f"""// 此文件由 clash-sub-override 自动生成，请勿手工修改。
// 导入节点数：{len(proxies)}
const importedProxies = {proxies_json};
const targetGroupName = {group_json};

function main(config) {{
  if (!config || typeof config !== "object") {{
    throw new Error("覆写输入不是有效的 Clash 配置对象");
  }}

  if (!Array.isArray(config.proxies)) {{
    config.proxies = [];
  }}
  if (!Array.isArray(config["proxy-groups"])) {{
    throw new Error("目标配置不存在 proxy-groups");
  }}

  const existingProxyNames = new Set(
    config.proxies
      .filter((proxy) => proxy && typeof proxy.name === "string")
      .map((proxy) => proxy.name)
  );

  for (const proxy of importedProxies) {{
    if (!existingProxyNames.has(proxy.name)) {{
      config.proxies.push(proxy);
      existingProxyNames.add(proxy.name);
    }}
  }}

  const targetGroups = config["proxy-groups"].filter(
    (group) => group && group.name === targetGroupName
  );
  if (targetGroups.length === 0) {{
    throw new Error(`找不到目标策略组：${{targetGroupName}}`);
  }}

  const importedNames = importedProxies.map((proxy) => proxy.name);
  for (const group of targetGroups) {{
    if (!Array.isArray(group.proxies)) {{
      group.proxies = [];
    }}
    const groupNames = new Set(group.proxies);
    for (const name of importedNames) {{
      if (!groupNames.has(name)) {{
        group.proxies.push(name);
        groupNames.add(name);
      }}
    }}
  }}

  return config;
}}
"""


def write_output(path_value: str, content: str) -> None:
    if path_value == "-":
        sys.stdout.write(content)
        return

    path = Path(path_value).expanduser()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
        temp_path = Path(temp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temp_path, 0o600)
            os.replace(temp_path, path)
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise
    except OSError as exc:
        raise AppError(f"写入输出文件失败：{exc}") from exc


def run(args: argparse.Namespace) -> tuple[int, Path | None]:
    source = args.source or os.environ.get("CLASH_SUBSCRIPTION_URL")
    if not source:
        raise AppError("必须使用 --source 指定订阅，或设置 CLASH_SUBSCRIPTION_URL")
    if args.timeout <= 0:
        raise AppError("--timeout 必须大于 0")

    include = compile_pattern(args.include, "--include")
    exclude = compile_pattern(args.exclude, "--exclude")
    raw = read_source(
        source,
        timeout=args.timeout,
        user_agent=args.user_agent,
        insecure=args.insecure,
    )
    proxies = parse_proxies(raw)
    proxies = select_and_rename(
        proxies,
        prefix=args.prefix,
        include=include,
        exclude=exclude,
    )
    script = render_script(proxies, args.group)
    write_output(args.output, script)
    output_path = None if args.output == "-" else Path(args.output).expanduser().resolve()
    return len(proxies), output_path


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        count, output_path = run(args)
    except AppError as exc:
        parser.exit(1, f"错误：{exc}\n")

    if output_path is not None:
        print(f"已生成 {output_path}，包含 {count} 个节点。", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
