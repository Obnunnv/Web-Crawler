"""Content extraction and a registry for optional document formats."""
from __future__ import annotations

from html.parser import HTMLParser
import json
import re
from typing import Any, Protocol
from xml.etree import ElementTree as ET

from .urls import normalize_url

MAX_LINKS = 5000


def clean(text: str) -> str:
    return " ".join(text.split())


def resolve(value: str, base: str) -> str | None:
    try:
        return normalize_url(value, base)
    except (ValueError, UnicodeError):
        return None


def decode(body: bytes, content_type: str) -> str:
    match = re.search(r"charset\s*=\s*[\x22']?([\w.-]+)", content_type, re.I)
    charset = match.group(1) if match else "utf-8"
    try:
        return body.decode(charset, errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


class HTMLExtractor(HTMLParser):
    def __init__(self, base: str):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.title = ""
        self.description = ""
        self.canonical = None
        self.headings: list[str] = []
        self.links: list[str] = []
        self.link_set: set[str] = set()
        self.structured: list[Any] = []
        self.words: list[str] = []
        self.hidden: list[str] = []
        self.capture: str | None = None
        self.buffer: list[str] = []
        self.json_buffer: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag in {"script", "style", "noscript", "template"}:
            if tag == "script" and (a.get("type") or "").lower() == "application/ld+json":
                self.json_buffer = []
            self.hidden.append(tag)
        if self.hidden:
            return
        if tag == "base" and a.get("href"):
            self.base = resolve(a["href"] or "", self.base) or self.base
        if tag == "meta" and (a.get("name") or "").lower() == "description":
            self.description = a.get("content") or ""
        if tag == "link" and "canonical" in (a.get("rel") or "").lower().split():
            self.canonical = resolve(a.get("href") or "", self.base)
        if tag in {"a", "area"} and a.get("href") and len(self.links) < MAX_LINKS:
            link = resolve(a["href"] or "", self.base)
            if link and link not in self.link_set:
                self.links.append(link)
                self.link_set.add(link)
        if tag in {"title", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self.capture = tag
            self.buffer = []

    def handle_endtag(self, tag: str) -> None:
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
                if tag == "script" and self.json_buffer is not None:
                    try:
                        self.structured.append(json.loads("".join(self.json_buffer)))
                    except (ValueError, RecursionError):
                        pass
                    self.json_buffer = None
            return
        if tag == self.capture:
            value = clean(" ".join(self.buffer))
            if tag == "title":
                self.title = value
            elif value:
                self.headings.append(value)
            self.capture = None

    def handle_data(self, data: str) -> None:
        if self.hidden:
            if self.json_buffer is not None:
                self.json_buffer.append(data)
            return
        if self.capture:
            self.buffer.append(data)
        if self.capture != "title":
            self.words.append(data)

    def result(self) -> dict[str, Any]:
        return {"title": self.title, "description": self.description,
                "canonical": self.canonical, "headings": self.headings,
                "links": self.links, "text": clean(" ".join(self.words)),
                "structured": self.structured, "type": "html"}


def safe_xml(body: bytes) -> ET.Element:
    # Strip NULs for detection of UTF-16/32 encoded declarations.
    if re.search(br"<!\s*(?:DOCTYPE|ENTITY)", body.replace(b"\x00", b""), re.I):
        raise ValueError("XML declarations of DTDs or entities are forbidden")
    return ET.fromstring(body)


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def extract_sitemap(body: bytes, max_bytes: int = 5_000_000) -> tuple[bool, list[str]]:
    if body.startswith(b"\x1f\x8b"):
        import gzip
        import io
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(body)) as stream:
                body = stream.read(max_bytes + 1)
        except (OSError, EOFError) as exc:
            raise ValueError("Invalid compressed sitemap") from exc
    if len(body) > max_bytes:
        raise ValueError("Sitemap exceeds byte limit")
    root = safe_xml(body)
    name = local_name(root.tag)
    if name not in {"urlset", "sitemapindex"}:
        raise ValueError("Not a sitemap")
    urls = [clean(e.text or "") for e in root.iter() if local_name(e.tag) == "loc"]
    return name == "sitemapindex", urls[:MAX_LINKS]


class Extractor(Protocol):
    def __call__(self, body: bytes, content_type: str, url: str) -> dict[str, Any]: ...


def xml_extract(body: bytes, content_type: str, url: str) -> dict[str, Any]:
    root = safe_xml(body)
    title = ""
    links: list[str] = []
    for element in root.iter():
        tag = local_name(element.tag)
        if tag == "title" and not title:
            title = clean(element.text or "")
        if tag in {"link", "loc"} and len(links) < MAX_LINKS:
            target = element.attrib.get("href") or element.text or ""
            resolved = resolve(target.strip(), url)
            if resolved and resolved not in links:
                links.append(resolved)
    return {"title": title, "text": clean(" ".join(root.itertext())),
            "links": links, "type": "xml", "root": local_name(root.tag)}


def pdf_extract(body: bytes, content_type: str, url: str) -> dict[str, Any]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ValueError("PDF extraction requires the optional pdf extra") from exc
    import io
    reader = PdfReader(io.BytesIO(body))
    if len(reader.pages) > 500:
        raise ValueError("PDF exceeds page limit")
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    return {"title": str((reader.metadata or {}).get("/Title", "")),
            "text": clean(text), "links": [], "type": "pdf"}


def html_extract(body: bytes, content_type: str, url: str) -> dict[str, Any]:
    parser = HTMLExtractor(url)
    parser.feed(decode(body, content_type))
    parser.close()
    return parser.result()


EXTRACTORS: dict[str, Extractor] = {
    "text/html": html_extract,
    "application/xhtml+xml": html_extract,
    "application/xml": xml_extract,
    "text/xml": xml_extract,
    "application/rss+xml": xml_extract,
    "application/atom+xml": xml_extract,
    "application/pdf": pdf_extract,
}


def extract(body: bytes, content_type: str, url: str) -> dict[str, Any]:
    mime = content_type.split(";", 1)[0].strip().lower()
    extractor = EXTRACTORS.get(mime)
    if extractor is None:
        if mime == "text/plain":
            return {"title": "", "text": clean(decode(body, content_type)), "links": [], "type": "text"}
        raise ValueError(f"Unsupported content type: {mime}")
    return extractor(body, content_type, url)


