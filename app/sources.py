from __future__ import annotations

import hashlib
import ipaddress
import socket
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup


USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124 Safari/537.36"
)
BROWSER_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}


@dataclass(frozen=True)
class SourceSnapshot:
    ref: str
    text: str
    sha256: str
    captured_at: str


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def safe_source_ref(ref: str) -> str:
    if ref.startswith(("http://", "https://")):
        parts = urlsplit(ref)
        return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
    return ref


def normalize_ref(ref: str) -> str:
    """去掉首尾空白和 Windows「复制为路径」带上的外层引号。"""
    cleaned = ref.strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in "\"'":
        cleaned = cleaned[1:-1].strip()
    return cleaned


def is_public_http_url(url: str) -> bool:
    """只允许公网 http/https，拒绝内网、回环、链路本地等地址（SSRF 防护）。"""
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return False
    port = parts.port or (443 if parts.scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(parts.hostname, port)
    except socket.gaierror:
        return False
    for info in infos:
        try:
            address = ipaddress.ip_address(info[4][0])
        except ValueError:
            return False
        if (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_multicast
            or address.is_reserved
            or address.is_unspecified
        ):
            return False
    return True


def html_to_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for node in soup(["script", "style", "nav", "footer", "aside"]):
        node.decompose()
    return "\n".join(part.strip() for part in soup.stripped_strings if part.strip())


def fetch_url_text(url: str, max_chars: int, max_download_bytes: int) -> str:
    if not is_public_http_url(url):
        raise ValueError(f"拒绝抓取非公网地址：{url}")
    response = requests.get(
        url,
        timeout=30,
        headers=BROWSER_HEADERS,
        stream=True,
    )
    response.raise_for_status()
    chunks: list[bytes] = []
    downloaded = 0
    for chunk in response.iter_content(chunk_size=65_536):
        downloaded += len(chunk)
        if downloaded > max_download_bytes:
            raise ValueError(f"网页超过下载上限 {max_download_bytes} bytes")
        chunks.append(chunk)
    encoding = response.encoding or response.apparent_encoding or "utf-8"
    return html_to_text(b"".join(chunks).decode(encoding, errors="replace"))[:max_chars]


def load_source(ref: str, max_chars: int, max_download_bytes: int = 2_000_000) -> SourceSnapshot:
    ref = normalize_ref(ref)
    if ref.startswith(("http://", "https://")):
        text = fetch_url_text(ref, max_chars, max_download_bytes)
    else:
        path = Path(ref).expanduser().resolve()
        if path.is_dir():
            raise ValueError(f"输入的是文件夹而不是文件：{path}；请指向文件夹里的某个具体文件，例如 {path}\\example.txt")
        if not path.is_file():
            raise FileNotFoundError(f"输入文件不存在：{path}")
        text = path.read_text(encoding="utf-8-sig")[:max_chars]
    if not text.strip():
        raise ValueError("输入内容为空")
    return SourceSnapshot(
        ref=safe_source_ref(ref),
        text=text,
        sha256=sha256_text(text),
        captured_at=datetime.now(timezone.utc).isoformat(),
    )
