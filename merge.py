import json
import hashlib
import logging
from copy import deepcopy
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

INPUT = "depot.json"
OUTPUT = "merged.json"

MAX_DEPTH = 5
TIMEOUT = 15

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s: %(message)s"
)

visited = set()

result = {
    "sites": [],
    "parses": [],
    "lives": []
}

site_keys = set()
parse_keys = set()
live_keys = set()

stats = {
    "sources": 0,
    "sites": 0,
    "failed": 0
}


def fetch_json(url):
    """下载并解析 JSON 配置。"""

    request = Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0"
        }
    )

    with urlopen(request, timeout=TIMEOUT) as response:
        content = response.read().decode("utf-8-sig")

    return json.loads(content)


def normalize_url(value, base):
    """将相对 URL 转为绝对 URL。"""

    if not isinstance(value, str):
        return value

    if value.startswith(("http://", "https://")):
        return value

    if value.startswith("//"):
        return urlparse(base).scheme + ":" + value

    if value.startswith(("./", "../", "/")):
        return urljoin(base, value)

    return value


def unique_key(item):
    """生成去重标识。"""

    content = json.dumps(
        item,
        ensure_ascii=False,
        sort_keys=True
    )

    return hashlib.sha256(
        content.encode("utf-8")
    ).hexdigest()


def add_site(site, base):
    """合并单个点播站点。"""

    if not isinstance(site, dict):
        return

    site = deepcopy(site)

    for field in ("api", "jar", "ext", "playUrl"):
        if field in site:
            site[field] = normalize_url(site[field], base)

    # 不同来源的同名 key 可能对应不同站点。
    # 优先按接口和扩展配置识别重复项。
    identity = unique_key({
        "type": site.get("type"),
        "api": site.get("api"),
        "ext": site.get("ext"),
        "jar": site.get("jar")
    })

    if identity in site_keys:
        return

    site_keys.add(identity)

    # 为合并后的站点生成唯一 key。
    site["key"] = "merged_" + identity[:16]

    result["sites"].append(site)

    stats["sites"] += 1


def add_parse(parse, base):
    """合并解析线路。"""

    if not isinstance(parse, dict):
        return

    parse = deepcopy(parse)

    if "url" in parse:
        parse["url"] = normalize_url(
            parse["url"],
            base
        )

    identity = unique_key(parse)

    if identity in parse_keys:
        return

    parse_keys.add(identity)

    result["parses"].append(parse)


def add_live(live, base):
    """合并直播配置。"""

    if not isinstance(live, dict):
        return

    live = deepcopy(live)

    if "url" in live:
        live["url"] = normalize_url(
            live["url"],
            base
        )

    identity = unique_key(live)

    if identity in live_keys:
        return

    live_keys.add(identity)

    result["lives"].append(live)


def merge_config(config, base):
    """合并普通点播配置。"""

    # 保留首个来源的全局配置。
    for key, value in config.items():
        if key not in (
            "sites",
            "parses",
            "lives",
            "urls"
        ):
            if key not in result:
                if key in ("spider", "wallpaper", "logo"):
                    value = normalize_url(value, base)

                result[key] = deepcopy(value)

    for site in config.get("sites", []):
        add_site(site, base)

    for parse in config.get("parses", []):
        add_parse(parse, base)

    for live in config.get("lives", []):
        add_live(live, base)


def process_source(url, depth=0):
    """递归处理单仓和多仓配置。"""

    if depth > MAX_DEPTH:
        logging.warning("超过递归深度: %s", url)
        return

    if url in visited:
        return

    visited.add(url)

    logging.info("读取: %s", url)

    try:
        config = fetch_json(url)

        if not isinstance(config, dict):
            raise ValueError("配置不是 JSON 对象")

        stats["sources"] += 1

        # 多仓配置
        if isinstance(config.get("urls"), list):
            for entry in config["urls"]:
                if not isinstance(entry, dict):
                    continue

                child_url = entry.get("url")

                if not child_url:
                    continue

                child_url = normalize_url(
                    child_url,
                    url
                )

                process_source(
                    child_url,
                    depth + 1
                )

        # 普通点播配置
        if isinstance(config.get("sites"), list):
            merge_config(config, url)

    except Exception as error:
        stats["failed"] += 1

        logging.error(
            "读取失败 %s: %s",
            url,
            error
        )


def main():
    result["lives"].append({
    "name": "我的去重直播源",
    "type": 1,
    "url": "https://liuxinglangya.github.io/my-tvbox/live.txt",
    "playerType": 1
})


    with open(INPUT, "r", encoding="utf-8-sig") as f:
        depot = json.load(f)

    for entry in depot.get("urls", []):
        if not isinstance(entry, dict):
            continue

        url = entry.get("url")

        if url:
            process_source(url)
    result.setdefault("lives", [])

    live_url = "https://liuxinglangya.github.io/my-tvbox/live.txt"

    result["lives"] = [
        live for live in result["lives"]
        if not (
            isinstance(live, dict)
            and live.get("name") == "我的去重直播源"
        )
    ]

    result["lives"].append({
        "name": "我的去重直播源",
        "type": 1,
        "url": live_url,
        "playerType": 1
    })

    if not result["sites"]:
        raise RuntimeError(
            "未获取到任何点播站点，保留旧配置"
        )
    result["lives"] = [{
        "name": "我的去重直播源",
        "type": 0,
        "url": "https://liuxinglangya.github.io/my-tvbox/live.txt",
        "playerType": 1
    }]
    output = Path(OUTPUT)
    temporary = output.with_suffix(".json.tmp")

    with open(
        temporary,
        "w",
        encoding="utf-8"
    ) as f:

        json.dump(
            result,
            f,
            ensure_ascii=False,
            indent=2
        )

    temporary.replace(output)

    logging.info("合并完成")
    logging.info("成功读取配置: %s", stats["sources"])
    logging.info("读取失败: %s", stats["failed"])
    logging.info("点播站点: %s", stats["sites"])
    logging.info("解析线路: %s", len(result["parses"]))
    logging.info("直播配置: %s", len(result["lives"]))
    logging.info("输出文件: %s", OUTPUT)


if __name__ == "__main__":
    main()
