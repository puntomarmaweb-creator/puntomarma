"""
Sanitizador HTML seguro (sin dependencias externas) para el contenido enriquecido del blog.

Permite formato editorial (párrafos, subtítulos, negrita, cursiva, listas, citas, enlaces),
imágenes (subidas o por URL) y videos embebidos (YouTube, Vimeo o archivos MP4/WebM directos),
eliminando cualquier script, evento inline o protocolo inseguro.
"""
from html import escape
from html.parser import HTMLParser
import re
from urllib.parse import urlparse

ALLOWED_TAGS = {
    "p",
    "br",
    "strong",
    "b",
    "em",
    "i",
    "u",
    "s",
    "h2",
    "h3",
    "h4",
    "ul",
    "ol",
    "li",
    "blockquote",
    "hr",
    "a",
    "figure",
    "figcaption",
    "img",
    "div",
    "span",
    "iframe",
    "video",
    "source",
}

VOID_TAGS = {"br", "hr", "img", "source"}

ALLOWED_CLASSES = {
    "blog-figure",
    "blog-video-embed",
    "blog-align-center",
    "blog-callout",
}

TRUSTED_IFRAME_PREFIXES = (
    "https://www.youtube.com/embed/",
    "https://www.youtube-nocookie.com/embed/",
    "https://player.vimeo.com/video/",
)

_HTML_TAG_DETECTOR = re.compile(
    r"<\s*(p|h[1-6]|ul|ol|li|blockquote|figure|div|iframe|video|img|br|hr)\b",
    re.IGNORECASE,
)


def plain_text_to_html_if_needed(content: str) -> str:
    """Convierte texto plano antiguo (separado por saltos de línea) en párrafos HTML limpios."""
    if not content:
        return ""
    stripped = content.strip()
    if not stripped:
        return ""
    if _HTML_TAG_DETECTOR.search(stripped):
        return stripped

    paragraphs = re.split(r"\n\s*\n", stripped)
    blocks = []
    for para in paragraphs:
        lines = [escape(line.strip()) for line in para.splitlines() if line.strip()]
        if lines:
            blocks.append(f"<p>{'<br>'.join(lines)}</p>")
    return "\n".join(blocks)


def _is_safe_url(url: str, *, allow_mailto: bool = False) -> bool:
    cleaned = url.strip()
    if not cleaned:
        return False
    if cleaned.startswith("/") and not cleaned.startswith("//"):
        return True
    parsed = urlparse(cleaned)
    allowed_schemes = {"http", "https"}
    if allow_mailto:
        allowed_schemes |= {"mailto", "tel"}
    return parsed.scheme.lower() in allowed_schemes and bool(parsed.netloc or parsed.path)


def _is_trusted_iframe_url(url: str) -> bool:
    cleaned = url.strip()
    return any(cleaned.startswith(prefix) for prefix in TRUSTED_IFRAME_PREFIXES)


def _filter_classes(raw_class: str) -> str:
    tokens = [tok for tok in raw_class.split() if tok in ALLOWED_CLASSES]
    return " ".join(tokens)


class _BlogHTMLSanitizer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0
        self._skipped_tags = {"script", "style", "object", "embed", "form", "svg", "math"}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]):
        tag = tag.lower()
        if tag in self._skipped_tags:
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return

        # Normalizar h1 dentro del cuerpo a h2 para respetar jerarquía semántica del artículo
        if tag == "h1":
            tag = "h2"

        if tag not in ALLOWED_TAGS:
            return

        attr_map = {k.lower(): (v or "") for k, v in attrs if k}
        safe_attrs: list[tuple[str, str]] = []

        if "class" in attr_map:
            filtered_cls = _filter_classes(attr_map["class"])
            if filtered_cls:
                safe_attrs.append(("class", filtered_cls))

        if tag == "a":
            href = attr_map.get("href", "").strip()
            if _is_safe_url(href, allow_mailto=True):
                safe_attrs.append(("href", href))
                if attr_map.get("target") == "_blank":
                    safe_attrs.append(("target", "_blank"))
                    safe_attrs.append(("rel", "noopener noreferrer"))
            else:
                return

        elif tag == "img":
            src = attr_map.get("src", "").strip()
            if not _is_safe_url(src):
                return
            safe_attrs.append(("src", src))
            safe_attrs.append(("alt", attr_map.get("alt", "").strip()))
            safe_attrs.append(("loading", "lazy"))

        elif tag == "iframe":
            src = attr_map.get("src", "").strip()
            if not _is_trusted_iframe_url(src):
                return
            safe_attrs.append(("src", src))
            safe_attrs.append(("title", attr_map.get("title", "Video embebido").strip() or "Video embebido"))
            safe_attrs.append(("loading", "lazy"))
            safe_attrs.append(("allow", "accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"))
            safe_attrs.append(("allowfullscreen", "allowfullscreen"))
            safe_attrs.append(("referrerpolicy", "strict-origin-when-cross-origin"))

        elif tag == "video":
            src = attr_map.get("src", "").strip()
            if src:
                if not _is_safe_url(src):
                    return
                safe_attrs.append(("src", src))
            safe_attrs.append(("controls", "controls"))
            safe_attrs.append(("preload", "metadata"))

        elif tag == "source":
            src = attr_map.get("src", "").strip()
            if not _is_safe_url(src):
                return
            safe_attrs.append(("src", src))
            media_type = attr_map.get("type", "").strip()
            if media_type in {"video/mp4", "video/webm", "video/ogg"}:
                safe_attrs.append(("type", media_type))

        rendered_attrs = "".join(f' {k}="{escape(v, quote=True)}"' for k, v in safe_attrs)
        self.parts.append(f"<{tag}{rendered_attrs}>")

    def handle_endtag(self, tag: str):
        tag = tag.lower()
        if tag in self._skipped_tags:
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        if tag == "h1":
            tag = "h2"
        if tag in ALLOWED_TAGS and tag not in VOID_TAGS:
            self.parts.append(f"</{tag}>")

    def handle_data(self, data: str):
        if self._skip_depth == 0 and data:
            self.parts.append(escape(data))


def sanitize_blog_html(raw_html: str) -> str:
    """Limpia y valida el HTML del artículo conservando formato, imágenes y videos seguros."""
    normalized = plain_text_to_html_if_needed(raw_html or "")
    if not normalized:
        return ""
    parser = _BlogHTMLSanitizer()
    parser.feed(normalized)
    parser.close()
    return "".join(parser.parts).strip()

