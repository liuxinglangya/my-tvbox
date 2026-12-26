# TVBox Live Merge
# 直播源自动合并去重

import urllib.request
import urllib.parse
from pathlib import Path
from collections import OrderedDict

SOURCE_FILE = Path("live-sources.txt")
OUTPUT_FILE = Path("live.txt")

MAX_SIZE = 5 * 1024 * 1024
TIMEOUT = 20


def download(url):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0"
        }
    )

    with urllib.request.urlopen(
        req,
        timeout=TIMEOUT
    ) as response:
        data = response.read(MAX_SIZE + 1)

    if len(data) > MAX_SIZE:
        raise ValueError("Source too large")

    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            pass

    raise ValueError("Unsupported encoding")


def valid_url(url):
    parsed = urllib.parse.urlsplit(url)

    return (
        parsed.scheme.lower() in (
            "http",
            "https",
            "rtmp",
            "rtsp",
            "rtp",
            "udp"
        )
        and bool(parsed.netloc)
    )


def parse_txt(text):
    channels = []
    group = "未分组"

    for line in text.splitlines():
        line = line.strip()

        if not line or line.startswith("#"):
            continue

        if "," not in line:
            continue

        name, url = line.split(",", 1)

        name = name.strip()
        url = url.strip()

        if url == "#genre#":
            group = name or "未分组"
            continue

        if not name or not valid_url(url):
            continue

        channels.append((group, name, url))

    return channels


def parse_m3u(text):
    channels = []
    name = None
    group = "未分组"

    for line in text.splitlines():
        line = line.strip()

        if line.startswith("#EXTINF:"):
            info = line.split(",", 1)

            name = (
                info[1].strip()
                if len(info) > 1
                else None
            )

            group = "未分组"

            import re

            match = re.search(
                r'group-title="([^"]*)"',
                line
            )

            if match:
                group = match.group(1) or "未分组"

        elif line.startswith("#"):
            continue

        elif name and valid_url(line):
            channels.append((group, name, line))
            name = None

    return channels


def parse_source(text):
    if "#EXTINF:" in text:
        return parse_m3u(text)

    return parse_txt(text)


def main():
    if not SOURCE_FILE.exists():
        raise SystemExit(
            "Missing live-sources.txt"
        )

    sources = [
        line.strip()
        for line in SOURCE_FILE.read_text(
            encoding="utf-8-sig"
        ).splitlines()
        if line.strip()
        and not line.strip().startswith("#")
    ]

    if not sources:
        raise SystemExit("No live sources")

    groups = OrderedDict()
    seen = set()

    total = 0
    success = 0
    failed = 0

    for source in sources:
        print("Downloading:", source)

        try:
            text = download(source)
            channels = parse_source(text)

            if not channels:
                raise ValueError(
                    "No valid channels found"
                )

            success += 1

            for group, name, url in channels:
                total += 1

                key = (name, url)

                if key in seen:
                    continue

                seen.add(key)

                if group not in groups:
                    groups[group] = []

                groups[group].append(
                    (name, url)
                )

        except Exception as error:
            failed += 1
            print("FAILED:", error)

    if success == 0 or not seen:
        raise SystemExit(
            "No valid data. Old file preserved."
        )

    lines = []

    for group, channels in groups.items():
        lines.append(
            f"{group},#genre#"
        )

        for name, url in channels:
            lines.append(
                f"{name},{url}"
            )

        lines.append("")

    content = "\n".join(lines).rstrip() + "\n"

    # 先写临时文件，成功后替换
    temp = OUTPUT_FILE.with_suffix(".tmp")

    temp.write_text(
        content,
        encoding="utf-8"
    )

    temp.replace(OUTPUT_FILE)

    print("Sources:", len(sources))
    print("Successful:", success)
    print("Failed:", failed)
    print("Original channel lines:", total)
    print("Unique channel lines:", len(seen))
    print("Duplicates removed:", total - len(seen))
    print("Live merge completed")


if __name__ == "__main__":
    main()
