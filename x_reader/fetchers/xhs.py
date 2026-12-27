# -*- coding: utf-8 -*-
"""
Xiaohongshu (RED) note fetcher — three-tier fallback:

1. Jina Reader (fast, no deps)
2. Playwright + saved session (handles 451/403)
3. Error with login instructions

Install browser tier: pip install "x-reader[browser]" && playwright install chromium
"""

from loguru import logger
from typing import Dict, Any
from pathlib import Path
import re
from urllib.parse import unquote, urlparse

from x_reader.fetchers.jina import fetch_via_jina
from x_reader.routing import is_local_only_enabled


_XHS_HOSTS = ("xiaohongshu.com", "rednote.com", "xhslink.com")
# Jina Reader now reports redirects with a "Final URL:" header line. The header
# parser does not know it, so the line ends up at the top of the returned text.
_FINAL_URL_LINE = re.compile(r"^\s*Final URL:\s*(\S+)\s*$", re.IGNORECASE | re.MULTILINE)
_UNAVAILABLE_MARKERS = (
    "this page isn't available", "this page isn’t available", "this page is not available",
    "page not found", "页面不见了", "页面不存在", "内容不存在", "笔记不存在",
    "当前内容无法展示", "该内容无法展示", "内容无法查看", "笔记已删除", "该笔记已被删除",
)
_UNAVAILABLE_ERROR_CODES = {"300031"}


def _is_xhs_host(url: str) -> bool:
    host = (urlparse(url or "").hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in _XHS_HOSTS)


def _unavailable_url(url: str) -> bool:
    """True when a Xiaohongshu/rednote URL is the site's 404 / unavailable page."""
    if not url:
        return False
    decoded = unquote(url)
    parsed = urlparse(decoded)
    path = parsed.path.lower().rstrip("/")
    if path == "/404" or path.startswith("/404/") or path.endswith("/404"):
        return True
    if not _is_xhs_host(decoded):
        return False
    query = parsed.query.lower()
    if any(("error_code=" + code) in query for code in _UNAVAILABLE_ERROR_CODES):
        return True
    if "source=/404" in query:
        return True
    return any(marker in decoded.lower() for marker in _UNAVAILABLE_MARKERS)


def _final_urls_in_text(text: str) -> list:
    return [m.group(1) for m in _FINAL_URL_LINE.finditer(text or "")]


def _valid_note(data: dict, final_url: str) -> bool:
    """Fail closed on deleted/login/security/404 pages and empty note content."""
    path = urlparse(final_url or "").path.lower().rstrip("/")
    if path in ("/404", "/login", "/loginwithredirect") or path.startswith("/404/"):
        return False

    content = str(data.get("content") or "")
    candidates = [final_url or "", str(data.get("url") or ""), str(data.get("source_url") or "")]
    candidates += _final_urls_in_text(content)
    if any(_unavailable_url(candidate) for candidate in candidates):
        return False

    title = str(data.get("title") or "").strip()
    content = str(data.get("content") or "").strip()
    if not content:
        return False
    # Decode percent-encoding so error_msg=Sorry%2C%20This%20Page%20Isn%27t... is caught.
    probe = unquote(title + " " + content[:1000]).lower().replace("’", "'")
    blocked = (
        "安全限制", "账号异常", "account abnormal", "switch account and retry",
        "你访问的页面不见了",
        "登录后推荐更懂你的笔记", "小红书 - 你的生活兴趣社区",
        "请打开小红书app扫码查看",
    ) + _UNAVAILABLE_MARKERS
    if any(marker.replace("’", "'") in probe for marker in blocked):
        return False

    # rednote's generic site shell ("rednote (小红书) - global lifestyle hub") with only
    # footer links is what the 404 page renders; it is never a note body.
    if "global lifestyle hub" in title.lower():
        body = _FINAL_URL_LINE.sub("", content)
        body = re.sub(r"(?im)^\s*(warning:.*|markdown content:)\s*$", "", body)
        body = re.sub(r"\]\([^)]*\)", "]", body)  # drop markdown link targets
        tokens = [a or b for a, b in re.findall(r"\[([^\]]*)\]|([^\[\]\n]+)", body)]
        allowed = {"terms of service", "privacy policy", "your privacy choices",
                   "law enforcement guidelines", "web", "explore", "red", "post",
                   "notifications", "more"}
        if all(t.strip().lower() in allowed or t.strip().startswith("©") for t in tokens):
            return False
    return True


async def fetch_xhs(url: str) -> Dict[str, Any]:
    """
    Fetch a Xiaohongshu note with three-tier fallback.

    Args:
        url: xiaohongshu.com or xhslink.com URL

    Returns:
        Dict with: title, content, author, url, platform
    """
    if not is_local_only_enabled():
        # Tier 1: Jina Reader
        try:
            logger.info(f"[XHS] Tier 1 — Jina: {url}")
            data = fetch_via_jina(url)
            content = data.get("content", "")
            title = data.get("title", "")
            if _valid_note(data, data.get("url") or url):
                return {
                    "title": title,
                    "content": content,
                    "author": data.get("author", ""),
                    "url": url,
                    "platform": "xhs",
                }
            logger.warning("[XHS] Jina returned login-wall stub, falling back to browser")
        except Exception as e:
            logger.warning(f"[XHS] Jina failed ({e}), falling back to browser")

    # Tier 2: Playwright with session
    if "xsec_token" not in url and "xiaohongshu.com/explore/" in url:
        logger.warning("[XHS] URL missing xsec_token, likely to get 404")

    from x_reader.fetchers.browser import get_session_path, SESSION_DIR

    session_path = get_session_path("xhs")
    if not Path(session_path).exists():
        # Tier 3: No session — guide user
        raise RuntimeError(
            f"❌ XHS requires a browser but no saved session was found.\n"
            f"   Run: x-reader login xhs\n"
            f"   Then retry this URL."
        )

    try:
        logger.info(f"[XHS] Tier 2 — Playwright with session: {url}")
        from x_reader.fetchers.browser import fetch_via_browser

        data = await fetch_via_browser(url, storage_state=session_path)

        # Validate final browser URL's *path*, not the query string:
        # XHS uses /404?redirectPath=... and can return an empty SPA shell.
        final_url = data.get("url") or url
        path = urlparse(final_url).path.lower().rstrip("/")
        if path in ("/explore", "/login") or not _valid_note(data, final_url):
            raise RuntimeError(
                "XHS blocked or empty: note content was not retrieved. "
                "Check link availability, xsec_token and local session freshness."
            )

        return {
            "title": data["title"],
            "content": data["content"],
            "author": data.get("author", ""),
            "url": url,
            "platform": "xhs",
        }
    except RuntimeError:
        # Playwright not installed
        raise
    except Exception as e:
        logger.error(f"[XHS] Browser fetch also failed: {e}")
        raise RuntimeError(
            f"❌ All XHS fetch methods failed.\n"
            f"   Last error: {e}\n"
            f"   Try: x-reader login xhs (to refresh session)"
        )
