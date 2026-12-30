"""Deterministic HTML and rendered-thread extraction, independent of the inbox."""
from __future__ import annotations

from functools import lru_cache
import gzip
from importlib.resources import files
import json
import re
from urllib.parse import quote, urljoin, urlsplit

from x_reader.fetchers import jina

TOKENIZER = "whisper-small-multilingual-bpe"
_SKIP = set("nav aside footer script style noscript template iframe canvas form button input select "
            "textarea dialog svg object embed audio video".split())
_NOISE = re.compile(
    r"(?:^|[\s_-])(?:ads?|advert(?:isement|ising)?|sponsored|sidebar|social-share|share-buttons|"
    r"newsletter|breadcrumbs?|cookie(?:-banner|-notice|-consent)?|related-posts|site-header|"
    r"site-footer|menu|pagination|comments?|promo|toolbar|navigation)(?:$|[\s_-])", re.I)
_HIDDEN = re.compile(r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden|"
                     r"opacity\s*:\s*0(?:\.0+)?)(?:\s*!important)?\s*(?:;|$)", re.I)
_HEADINGS = set("h1 h2 h3 h4 h5 h6".split())
_BLOCK = _HEADINGS | set("article section main header div p pre table ul ol li blockquote hr dl dt dd "
                         "figure figcaption address details summary".split())
_CJK = r"\u3400-\u9fff\uf900-\ufaff\u3040-\u30ff\uac00-\ud7af\U00020000-\U0002fa1f"
_WORD = re.compile(rf"[{_CJK}]|[^\W_{_CJK}]+")


@lru_cache(maxsize=1)
def _tokenizer():
    from tokenizers import Tokenizer
    raw = files("x_reader").joinpath("whisper-small.json.gz").read_bytes()
    return Tokenizer.from_buffer(gzip.decompress(raw))


def count_tokens(text):
    return len(_tokenizer().encode(text, add_special_tokens=False).ids)


def reduction(raw, clean):
    return round(100 * (raw - clean) / raw, 2) if raw else 0.0


def _size(text):
    return {"bytes": len(text.encode("utf-8")), "tokens": count_tokens(text)}


def _flat(text):
    return " ".join(text.split())


def _text(element):
    return _flat("".join(element.itertext())) if element is not None else ""


def _url(base, value):
    if not value or not value.strip() or len(value) > 8192:
        return ""
    try:
        target = urljoin(base, value.strip())
        parsed = urlsplit(target)
        if parsed.scheme.lower() not in ("", "http", "https", "mailto"):
            return ""
        if parsed.username is not None or "\\" in target:
            return ""
        return re.sub(r"[\s()<>\x00-\x1f]", lambda m: quote(m[0]), target)
    except ValueError:
        return ""


def _hidden(node, in_code=False):
    if not isinstance(node.tag, str) or node.tag in _SKIP or node.tag.startswith("{"):
        return True
    if ("hidden" in node.attrib or node.get("aria-hidden", "").lower() == "true"
            or node.get("role") in {"navigation", "complementary", "banner", "contentinfo", "dialog"}
            or _HIDDEN.search(node.get("style", ""))):
        return True
    if in_code:
        return False
    return bool(_NOISE.search(node.get("class", "") + " " + node.get("id", "")))


def _prune(node, depth=0, in_code=False):
    if depth > 180:
        raise ValueError("HTML nesting exceeds rendering budget")
    child_in_code = in_code or node.tag in ("pre", "code")
    kept = []
    for child in node:
        if _hidden(child, in_code=child_in_code):
            if child.tail:
                if kept:
                    kept[-1].tail = (kept[-1].tail or "") + child.tail
                else:
                    node.text = (node.text or "") + child.tail
        else:
            _prune(child, depth + 1, in_code=child_in_code)
            kept.append(child)
    node[:] = kept


def _article_data(root):
    for script in root.iter("script"):
        if script.get("type") != "application/ld+json":
            continue
        try:
            data = json.loads(script.text or "")
        except (ValueError, RecursionError):
            continue
        if isinstance(data, dict):
            data = data.get("@graph", [data])
        if isinstance(data, list):
            for obj in data:
                if isinstance(obj, dict) and obj.get("@type") in ("Article", "BlogPosting", "NewsArticle"):
                    return obj
    return {}


def _ld_string(value):
    # json.loads accepts escaped lone surrogates that cannot be emitted as UTF-8.
    return isinstance(value, str) and not re.search(r"[\ud800-\udfff]", value)


def _metadata(root, url):
    meta = {x.get("name", x.get("property", "")).lower(): _flat(x.get("content", ""))
            for x in root.iter("meta")}
    ld = _article_data(root)
    author = ld.get("author", [])
    names = []
    for person in author if isinstance(author, list) else [author]:
        name = person.get("name") if isinstance(person, dict) else person
        if _ld_string(name):
            names.append(name)
    base = _url(url, next((n.get("href") for n in root.iter("base") if n.get("href")), "")) or url
    canonical = next((n.get("href") for n in root.iter("link")
                      if "canonical" in n.get("rel", "").lower().split()), "")

    def field(key):
        return _flat(ld[key]) if _ld_string(ld.get(key)) else ""

    return base, {
        "title": meta.get("og:title") or field("headline") or _text(root.find(".//title")),
        "author": meta.get("author") or meta.get("article:author") or _flat(", ".join(names)),
        "date": meta.get("article:published_time") or meta.get("date") or field("datePublished"),
        "canonical_url": _url(base, canonical) or _url(base, meta.get("og:url")) or url,
    }


def _ticks(text, minimum):
    return "`" * max(minimum, 1 + max((len(run) for run in re.findall(r"`+", text)), default=0))


def _fence(node):
    code = node.find("code")
    classes = node.get("class", "") + " " + (code.get("class", "") if code is not None else "")
    language = re.search(r"(?:^|\s)lang(?:uage)?-([\w.+#-]+)", classes)
    # A syntax highlighter may split a single line into dozens of spans.

    def lines(n):
        yield n.text or ""
        for child in n:
            if child.tag == "br":
                yield "\n"
            else:
                yield from lines(child)
            yield child.tail or ""

    text = "".join(lines(node))
    fence = _ticks(text, 3)
    if not text.endswith("\n"):
        text += "\n"
    return fence + (language[1] if language else "") + "\n" + text + fence


def _literal(value):
    return re.sub(r"([\\`*\[\]<>])", r"\\\1", re.sub(r"\s+", " ", value or ""))


class _Renderer:
    def __init__(self, base):
        self.base = base
        self.link_budget = 2 * jina.MAX_RESPONSE_BYTES

    def inline(self, node):
        if node.tag == "br":
            return "  \n"
        if node.tag == "code":
            text = "".join(node.itertext()).replace("\n", " ")
            ticks = _ticks(text, 1)
            pad = " " if text.startswith("`") or text.endswith("`") else ""
            return ticks + pad + text + pad + ticks if text else ""
        chunks = [_literal(node.text)]
        for child in node:
            chunks.extend((self.inline(child), _literal(child.tail)))
        value = "".join(chunks)
        if node.tag in ("a", "img"):
            image = node.tag == "img"
            dest = _url(self.base, node.get("src" if image else "href"))
            label = _literal(node.get("alt")) if image else value.strip()
            if dest:
                self.link_budget -= len(dest) + len(label)
                if self.link_budget < 0:
                    raise ValueError("Links exceed rendering budget")
                return ("!" if image else "") + f"[{label or dest}]({dest})"
            return label
        mark = {"strong": "**", "b": "**", "em": "*", "i": "*", "del": "~~"}.get(node.tag)
        return mark + value + mark if mark and value.strip() else value

    def _cell(self, cell):
        if any(child.tag in _BLOCK for child in cell):
            text = "\n".join(part for part in self.flow(cell) if part)
        else:
            text = self.inline(cell)
        return text.strip().replace("|", "\\|").replace("\n", "<br>")

    def table(self, node):
        rows = []
        # HTML5 groups rows under thead/tbody/tfoot. Nested tables render in _cell.
        for tr in node.iterfind("./*/tr"):
            row = [self._cell(c) for c in tr if c.tag in ("td", "th")]
            if row:
                rows.append(row)
        if not rows:
            return ""
        width = max(map(len, rows))
        if len(rows) * width > 60000:
            raise ValueError("Table exceeds rendering budget")
        rows.insert(1, ["---"] * width)
        return "\n".join("| " + " | ".join(row + [""] * (width - len(row))) + " |" for row in rows)

    def blocks(self, node):
        tag = node.tag
        if tag == "pre":
            yield _fence(node)
        elif tag == "table":
            caption = node.find("caption")
            if caption is not None:
                yield self.inline(caption)
            yield self.table(node)
        elif tag in _HEADINGS:
            yield "#" * int(tag[1]) + " " + self.inline(node).strip()
        elif tag == "hr":
            yield "---"
        elif tag == "blockquote":
            yield "\n".join("> " + line for line in "\n\n".join(self.flow(node)).splitlines())
        elif tag in ("ol", "ul"):
            items = []
            start = node.get("start", "1")
            first = int(start) if re.fullmatch(r"[0-9]{1,9}", start) else 1
            for i, item in enumerate(node.findall("li")):
                mark = f"{first+i}. " if tag == "ol" else "- "
                body = "\n".join(self.flow(item))
                items.append(mark + body.replace("\n", "\n" + " " * len(mark)))
            yield "\n".join(items)
        else:
            yield from self.flow(node)

    def flow(self, node):
        pending = [_literal(node.text)]
        for child in node:
            if child.tag in _BLOCK:
                if line := "".join(pending).strip():
                    yield line
                pending = []
                yield from self.blocks(child)
            else:
                pending.append(self.inline(child))
            pending.append(_literal(child.tail))
        if line := "".join(pending).strip():
            yield line


def _byline(root):
    name = next((_text(n) for n in root.iter() if n.get("rel") == "author"
                 or n.get("itemprop") == "author" or n.get("data-testid") == "User-Name"
                 or "byline" in n.get("class", "").split()), "")
    stamp = root.find(".//time")
    return name, (stamp.get("datetime") or _text(stamp)) if stamp is not None else ""


def _permalink(post, body, base):
    # Quoted links in tweetText identify a different post. Prefer the timestamp
    # link, retaining the first standalone permalink for older snapshots.
    body_links = set(body.iter("a"))
    fallback = ("", None)
    for anchor in post.iter("a"):
        if anchor in body_links:
            continue
        link = _url(base, anchor.get("href"))
        if not link:
            continue
        parts = urlsplit(link)
        if parts.hostname and parts.hostname.lower().removeprefix("www.") not in (
                "x.com", "twitter.com", "mobile.twitter.com", "mobile.x.com"):
            continue
        match = re.search(r"/status/([0-9]+)(?:/|$)", parts.path)
        if match:
            if anchor.find(".//time") is not None:
                return link, match[1]
            if not fallback[0]:
                fallback = link, match[1]
    return fallback


def _thread(root, renderer):
    seen = set()
    for post in root.iter("article"):
        if post.get("data-testid") != "tweet" and "tweet" not in post.get("class", "").split():
            continue
        body = post.find(".//*[@data-testid='tweetText']")
        if body is None:
            body = next((n for n in post.iter() if "tweet-text" in n.get("class", "").split()), None)
        if body is None:
            continue
        link, identity = _permalink(post, body, renderer.base)
        if identity in seen:
            continue
        author, date = _byline(post)
        text = "\n\n".join(renderer.flow(body))
        if text:
            if identity:
                seen.add(identity)
            yield dict(author=author, date=date, url=link, text=text)


def extract_html(html: str, url: str = "") -> dict:
    """Return both renderings and exact counts for the decoded UTF-8 strings."""
    if len(html.encode()) > jina.MAX_RESPONSE_BYTES or jina._attribute_heavy(html) or jina._error_heavy(html):
        raise ValueError("HTML exceeds parser budget")
    try:
        root = jina._budgeted_parser(keep_json_ld=True).parse(html, scripting=True)
    except (jina.ParseBudgetExceeded, RecursionError) as exc:
        raise ValueError("HTML exceeds parser budget") from exc
    base, meta = _metadata(root, _url("", url))
    body = root.find("body")
    if body is None or _hidden(body):
        raise ValueError("No readable body")
    _prune(body)
    main = body.find(".//main")
    if main is None:
        main = body.find(".//*[@role='main']")
    region = main if main is not None else body
    renderer = _Renderer(base or meta["canonical_url"])
    posts = list(_thread(region, renderer))
    blocks = []
    if posts:
        meta["author"] = meta["author"] or posts[0]["author"]
        meta["date"] = meta["date"] or posts[0]["date"]
        meta["canonical_url"] = meta["canonical_url"] or posts[0]["url"]
        for i, post in enumerate(posts, 1):
            label = _literal(post["author"]) or f"Post {i}"
            if post["url"]:
                label = f"[{label}]({post['url']})"
            blocks.extend([("## " + label + " " + post["date"]).rstrip(), post["text"]])
    else:
        articles = list(region.iter("article"))
        if len(articles) == 1 and (main is None or _text(articles[0])):
            region = articles[0]
        author, date = _byline(region)
        meta["author"] = meta["author"] or author
        meta["date"] = meta["date"] or date
        h1 = _text(region.find(".//h1"))
        meta["title"] = h1 or meta["title"]
        blocks = [b for b in renderer.flow(region) if b.strip()]
        if blocks and meta["title"] and not h1:
            blocks.insert(0, "# " + _literal(meta["title"]))
    if not blocks:
        raise ValueError("No readable content in HTML")
    markdown = "\n\n".join(blocks) + "\n"
    compact = "\n".join(blocks) + "\n"
    raw = _size(html)
    stats = {"tokenizer": TOKENIZER, "raw": raw}
    for mode, text in (("markdown", markdown), ("llm-compact", compact)):
        size = _size(text)
        stats[mode] = {**size, "tokens_saved": raw["tokens"] - size["tokens"],
                       "token_reduction_pct": reduction(raw["tokens"], size["tokens"]),
                       "byte_reduction_pct": reduction(raw["bytes"], size["bytes"])}
    visible = " ".join(p["text"] for p in posts) if posts else " ".join(region.itertext())
    meta["word_count"] = sum(1 for _ in _WORD.finditer(visible))
    meta["token_estimate"] = stats["markdown"]["tokens"]
    return {"metadata": meta, "markdown": markdown, "llm-compact": compact,
            "posts": posts, "stats": stats}
