"""Pure article-structure and Medium-rendering helpers.

The generation script deliberately keeps model calls and network I/O elsewhere.
This module owns the deterministic part of the pipeline: parsing generated
packaging, composing one canonical masthead, selecting transcript context,
and producing Medium-safe HTML.
"""

from __future__ import annotations

import copy
import html
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlsplit

import markdown as md_lib


MEDIUM_TITLE_LIMIT = 100
_UNSPLASH_CAPTION_SUFFIX_RE = re.compile(r"\s+on\s+Unsplash\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class ArticleHeadings:
    """The three independently-rendered parts of a Medium masthead."""

    title: str
    subtitle: str = ""
    kicker: str = ""


@dataclass(frozen=True)
class TranscriptExcerpt:
    """One traceable window from the source transcript."""

    source_id: str
    text: str
    start_fraction: float
    end_fraction: float


@dataclass(frozen=True)
class TranscriptContext:
    """Prompt text plus the excerpts used to build it."""

    text: str
    excerpts: Tuple[TranscriptExcerpt, ...]


_FIELD_LABELS = {
    "title": "title",
    "titre": "title",
    "subtitle": "subtitle",
    "sub-title": "subtitle",
    "h3 subtitle": "subtitle",
    "sous-titre": "subtitle",
    "sous titre": "subtitle",
    "kicker": "kicker",
    "accroche": "kicker",
}

_LABEL_RE = re.compile(
    r"^(?P<label>title|titre|subtitle|sub-title|h3\s+subtitle|"
    r"sous[- ]titre|kicker|accroche)\s*:\s*(?P<value>.*)$",
    re.IGNORECASE,
)


def _clip_at_word(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    candidate = text[: limit + 1]
    clipped = (
        candidate.rsplit(" ", 1)[0]
        if " " in candidate
        else text[:limit]
    )
    return (clipped.rstrip(" ,:;-–—") or text[:limit].rstrip())[:limit]


def remove_em_dashes(value: str) -> str:
    """Replace em dashes with plain hyphens in reader-facing prose."""
    return (value or "").replace("—", "-")


def clean_heading_text(value: object, limit: int = MEDIUM_TITLE_LIMIT) -> str:
    """Return a single plain-text heading that is safe for metadata and HTML."""
    if not isinstance(value, str):
        return ""

    text = value.replace("<br>", " ").replace("<br/>", " ")
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(
        r"</?(?:h[1-6]|strong|b|em|i|p|div|span|script|style)(?:\s[^>]*)?>",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"^[\s>#*_`~-]+", "", text)
    text = re.sub(r"[\s*_`#]+$", "", text)
    text = text.strip('"“”«»\'')

    # Model responses sometimes leak a Markdown-wrapped field label.
    label_candidate = re.sub(r"[*_#`]", "", text).strip()
    match = _LABEL_RE.match(label_candidate)
    if match:
        text = match.group("value")

    # Masthead fields are plain text, so remove Markdown emphasis anywhere in
    # a structured response, not just at its edges.
    text = re.sub(r"[*_`~]+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return _clip_at_word(text, limit)


def normalize_medium_title(value: object, fallback: str = "Untitled article") -> str:
    """Normalize Medium's one-line, at-most-100-character API title."""
    title = clean_heading_text(value, MEDIUM_TITLE_LIMIT)
    return title or clean_heading_text(fallback, MEDIUM_TITLE_LIMIT) or "Untitled article"


def omit_unsplash_caption_suffix(value: str) -> str:
    """Remove only a trailing Unsplash brand label from an image caption."""
    return _UNSPLASH_CAPTION_SUFFIX_RE.sub("", value or "").rstrip()


def _json_object_from_response(raw: str) -> Optional[Dict[str, object]]:
    cleaned = raw.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def parse_article_headings(
    raw_response: str,
    fallback_title: str,
    output_language: str = "en",
) -> ArticleHeadings:
    """Parse structured JSON plus common legacy/labeled model responses."""
    raw = raw_response or ""
    parsed = _json_object_from_response(raw)
    values: Dict[str, object] = parsed if parsed is not None else {}

    if parsed is None:
        fields: Dict[str, str] = {}
        unlabelled: List[str] = []
        pending_field: Optional[str] = None

        for raw_line in raw.splitlines():
            line = raw_line.strip().rstrip("  ")
            if not line or line.startswith("```"):
                continue
            label_candidate = re.sub(r"[*_#`]", "", line).strip()
            match = _LABEL_RE.match(label_candidate)
            if match:
                normalized_label = re.sub(r"\s+", " ", match.group("label").lower())
                pending_field = _FIELD_LABELS.get(normalized_label)
                inline_value = match.group("value").strip()
                if pending_field and inline_value:
                    fields[pending_field] = inline_value
                    pending_field = None
                continue

            if pending_field:
                fields[pending_field] = line
                pending_field = None
            else:
                unlabelled.append(line)

        if not fields and unlabelled:
            fields["title"] = unlabelled[0]
            if len(unlabelled) > 1:
                fields["subtitle"] = unlabelled[1]
            if len(unlabelled) > 2:
                fields["kicker"] = unlabelled[2]
        values = fields

    title = normalize_medium_title(values.get("title"), fallback=fallback_title)
    subtitle = clean_heading_text(values.get("subtitle", ""), 160)
    kicker = clean_heading_text(values.get("kicker", ""), 50)

    # A leaked field name is not useful reader-facing copy.
    if subtitle.lower() in _FIELD_LABELS:
        subtitle = ""
    if kicker.lower() in _FIELD_LABELS:
        kicker = ""

    return ArticleHeadings(title=title, subtitle=subtitle, kicker=kicker)


def _strip_outer_code_fence(markdown: str) -> str:
    match = re.match(
        r"^\s*```(?:markdown|md)?\s*\n(?P<body>.*)\n```\s*$",
        markdown,
        flags=re.IGNORECASE | re.DOTALL,
    )
    return match.group("body") if match else markdown


def strip_generated_masthead(markdown: str) -> str:
    """Remove a model-generated masthead so presentation has one source of truth."""
    content = _strip_outer_code_fence(markdown or "").strip()
    lines = content.splitlines()
    in_fence = False
    h1_index: Optional[int] = None

    for index, line in enumerate(lines):
        if re.match(r"^\s*(```|~~~)", line):
            in_fence = not in_fence
            continue
        if not in_fence and re.match(r"^\s*#\s+\S", line):
            h1_index = index
            break

    remove_indexes = set()
    if h1_index is not None:
        meaningful_prefix = [line.strip() for line in lines[:h1_index] if line.strip()]
        leading_masthead = not meaningful_prefix or (
            len(meaningful_prefix) == 1
            and (
                re.match(r"^\*\*.+\*\*$", meaningful_prefix[0])
                or _LABEL_RE.match(
                    re.sub(r"[*_#`]", "", meaningful_prefix[0]).strip()
                )
            )
        )

        if not leading_masthead:
            h1_index = None

    if h1_index is not None:
        remove_indexes.add(h1_index)

        previous = h1_index - 1
        while previous >= 0 and not lines[previous].strip():
            previous -= 1
        if previous >= 0 and (
            re.match(r"^\s*\*\*.+\*\*\s*$", lines[previous])
            or re.match(r"^\s*#{2,6}\s+\S", lines[previous])
            or _LABEL_RE.match(re.sub(r"[*_#`]", "", lines[previous]).strip())
        ):
            remove_indexes.add(previous)

        following = h1_index + 1
        while following < len(lines) and not lines[following].strip():
            following += 1
        if following < len(lines) and re.match(r"^\s*#{3,6}\s+\S", lines[following]):
            remove_indexes.add(following)

    remaining: List[str] = []
    in_fence = False
    for index, line in enumerate(lines):
        if index in remove_indexes:
            continue
        if re.match(r"^\s*(```|~~~)", line):
            in_fence = not in_fence
        if not in_fence and re.match(r"^\s*#\s+", line):
            line = re.sub(r"^(\s*)#\s+", r"\1## ", line)
        remaining.append(line)

    body = "\n".join(remaining).strip()
    body = re.sub(
        r"^(?:Here(?:'s| is) (?:the )?(?:rewritten )?article:?|"
        r"Voici (?:l['’]article|la version réécrite)\s*:?)\s*\n+",
        "",
        body,
        flags=re.IGNORECASE,
    )
    return body.strip()


def _normalize_legacy_kicker(markdown: str) -> str:
    """Move leaked ``Kicker:``/``Accroche:`` copy into the masthead.

    Older generated files contain this field before the title, inside the body,
    or after the footer. A label is never reader-facing content, so keep its
    value once and remove every leaked label block.
    """
    lines = (markdown or "").splitlines()
    remove_indexes = set()
    kicker_value = ""

    for index, line in enumerate(lines):
        candidate = re.sub(r"^\s*#{1,6}\s*", "", line.strip())
        candidate = re.sub(r"^\*\*|\*\*$", "", candidate).strip()
        match = _LABEL_RE.match(candidate)
        if not match or _FIELD_LABELS.get(
            re.sub(r"\s+", " ", match.group("label").lower())
        ) != "kicker":
            continue

        remove_indexes.add(index)
        value = match.group("value").strip()
        if not value:
            following = index + 1
            while following < len(lines) and not lines[following].strip():
                following += 1
            if following < len(lines):
                possible_value = lines[following].strip()
                if not re.match(r"^(?:#{1,6}\s+|!\[|---$|```|~~~)", possible_value):
                    value = possible_value
                    remove_indexes.add(following)
        if value and not kicker_value:
            kicker_value = clean_heading_text(value, 50)

    if not remove_indexes:
        return markdown

    remaining = [line for index, line in enumerate(lines) if index not in remove_indexes]
    if not kicker_value:
        return "\n".join(remaining)

    # Do not duplicate a modern, already-composed kicker.
    title_index = next(
        (
            index
            for index, line in enumerate(remaining)
            if re.match(r"^\s*#{1,2}\s+\S", line)
        ),
        None,
    )
    if title_index is None:
        return "\n".join(remaining)

    previous = title_index - 1
    while previous >= 0 and not remaining[previous].strip():
        previous -= 1
    if previous >= 0 and re.match(r"^\s*\*\*.+\*\*\s*$", remaining[previous]):
        return "\n".join(remaining)

    remaining.insert(title_index, f"**{kicker_value}**")
    return "\n".join(remaining)


def compose_article_markdown(
    body_markdown: str,
    headings: ArticleHeadings,
) -> str:
    """Build exactly one canonical Markdown masthead followed by the article body."""
    body = strip_generated_masthead(body_markdown)
    parts: List[str] = []
    if headings.kicker:
        parts.append(f"**{headings.kicker}**")
    parts.append(f"# {normalize_medium_title(headings.title)}")
    if headings.subtitle:
        parts.append(f"### {clean_heading_text(headings.subtitle, 160)}")
    if body:
        parts.append(body)
    return "\n\n".join(parts).strip()


def _split_markdown_blocks(markdown: str) -> List[str]:
    """Split top-level blocks without treating blank lines in fences as boundaries."""
    blocks: List[str] = []
    current: List[str] = []
    fence: Optional[str] = None

    for line in (markdown or "").splitlines():
        fence_match = re.match(r"^\s*(`{3,}|~{3,})", line)
        if fence_match:
            marker = fence_match.group(1)[0]
            fence = None if fence == marker else marker
        if not line.strip() and fence is None:
            if current:
                blocks.append("\n".join(current).strip())
                current = []
            continue
        current.append(line)

    if current:
        blocks.append("\n".join(current).strip())
    return [block for block in blocks if block]


def _is_safe_prose_block(block: str) -> bool:
    first = block.lstrip().splitlines()[0] if block.strip() else ""
    return not (
        first.startswith(("#", ">", "```", "~~~", "![", "|"))
        or first == "---"
        or re.match(r"^(?:[-+*]|\d+[.)])\s+", first)
        or all(re.match(r"^\s*(?:[-+*]|\d+[.)])\s+", line) for line in block.splitlines())
    )


def insert_image_blocks(markdown: str, image_blocks: List[str]) -> str:
    """Place a cover first, then distribute images only after prose paragraphs."""
    if not image_blocks:
        return markdown
    blocks = _split_markdown_blocks(markdown)
    candidates = [index for index, block in enumerate(blocks) if _is_safe_prose_block(block)]
    extras = image_blocks[1:]
    insertions: Dict[int, List[str]] = {}

    for offset, image_block in enumerate(extras, 1):
        if candidates:
            candidate_position = min(
                len(candidates) - 1,
                (len(candidates) * offset) // (len(extras) + 1),
            )
            after_index = candidates[candidate_position]
        else:
            after_index = len(blocks) - 1
        insertions.setdefault(after_index, []).append(image_block.strip())

    rendered = [image_blocks[0].strip()]
    for index, block in enumerate(blocks):
        rendered.append(block)
        rendered.extend(insertions.get(index, []))
    return "\n\n".join(rendered).strip()


def insert_article_block(markdown: str, block: str, fraction: float = 0.5) -> str:
    """Insert media at a stable prose boundary without breaking lists or code."""
    blocks = _split_markdown_blocks(markdown)
    candidates = [index for index, item in enumerate(blocks) if _is_safe_prose_block(item)]
    if not candidates:
        return f"{markdown.rstrip()}\n\n{block.strip()}"
    bounded_fraction = min(1.0, max(0.0, fraction))
    position = min(len(candidates) - 1, round((len(candidates) - 1) * bounded_fraction))
    after_index = candidates[position]
    blocks.insert(after_index + 1, block.strip())
    return "\n\n".join(blocks).strip()


def _slice_on_word_boundaries(text: str, start: int, size: int) -> str:
    end = min(len(text), start + size)
    if start > 0:
        boundary = re.search(r"\s", text[start : min(start + 200, end)])
        if boundary:
            start += boundary.end()
    if end < len(text):
        boundary = list(re.finditer(r"\s", text[max(start, end - 200) : end]))
        if boundary:
            end = max(start, end - 200) + boundary[-1].start()
    return text[start:end].strip()


def select_transcript_context(
    transcript: str,
    max_chars: int,
    section_count: int = 8,
) -> TranscriptContext:
    """Select traceable, evenly-distributed source windows within a budget."""
    text = re.sub(r"[ \t]+", " ", transcript or "").strip()
    if not text:
        return TranscriptContext(text="", excerpts=())

    if len(text) <= max_chars:
        excerpt = TranscriptExcerpt("E01", text, 0.0, 1.0)
        return TranscriptContext(text=f"[E01]\n{text}", excerpts=(excerpt,))

    count = max(3, section_count)
    marker_budget = count * 8
    excerpt_size = max(500, (max_chars - marker_budget) // count)
    last_start = max(0, len(text) - excerpt_size)
    starts = [round(index * last_start / (count - 1)) for index in range(count)]

    excerpts: List[TranscriptExcerpt] = []
    rendered: List[str] = []
    for index, start in enumerate(starts, 1):
        excerpt_text = _slice_on_word_boundaries(text, start, excerpt_size)
        source_id = f"E{index:02d}"
        actual_start = text.find(excerpt_text, max(0, start - 200))
        if actual_start < 0:
            actual_start = start
        end = min(len(text), actual_start + len(excerpt_text))
        excerpts.append(
            TranscriptExcerpt(
                source_id,
                excerpt_text,
                actual_start / len(text),
                end / len(text),
            )
        )
        rendered.append(f"[{source_id}]\n{excerpt_text}")

    context_text = "\n\n".join(rendered)
    return TranscriptContext(
        text=context_text[:max_chars].rstrip(),
        excerpts=tuple(excerpts),
    )


def select_transcript_excerpts(
    transcript: str,
    max_chars: int,
    section_count: int = 8,
) -> str:
    """Compatibility sampler using the original human-readable labels."""
    text = re.sub(r"[ \t]+", " ", transcript or "").strip()
    if len(text) <= max_chars:
        return text

    count = max(3, section_count)
    marker_budget = count * 45
    excerpt_size = max(500, (max_chars - marker_budget) // count)
    last_start = max(0, len(text) - excerpt_size)
    starts = [round(index * last_start / (count - 1)) for index in range(count)]
    excerpts = []
    for index, start in enumerate(starts, 1):
        excerpt = _slice_on_word_boundaries(text, start, excerpt_size)
        excerpts.append(f"[Transcript excerpt {index} of {count}]\n{excerpt}")
    return "\n\n".join(excerpts)[:max_chars].rstrip()


def build_article_context(markdown: str, max_chars: int = 6000) -> str:
    """Create broad article context for packaging/tags instead of using only its lead."""
    text = re.sub(r"!\[[^\]]*\]\([^\n]+\)", " ", markdown or "")
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"^[>#*_`~-]+", "", text, flags=re.MULTILINE)
    text = re.sub(r"\s+", " ", text).strip()
    return select_transcript_excerpts(text, max_chars, section_count=3)



def _protect_fenced_code(markdown: str) -> Tuple[str, Dict[str, str]]:
    protected: Dict[str, str] = {}
    pattern = re.compile(
        r"(?ms)^(?P<fence>`{3,}|~{3,})[^\n]*\n.*?^(?P=fence)[ \t]*$"
    )

    def replace(match: re.Match) -> str:
        token = f"CODEXFENCE{len(protected)}TOKEN"
        protected[token] = match.group(0)
        return token

    return pattern.sub(replace, markdown), protected


def _extract_legacy_unsplash_images_from_fences(markdown: str) -> str:
    """Rescue stock images that the old inserter accidentally put inside code."""
    fence_pattern = re.compile(
        r"(?ms)^(?P<opening>(?P<fence>`{3,}|~{3,})[^\n]*\n)"
        r"(?P<body>.*?)^(?P<closing>(?P=fence)[ \t]*$)"
    )

    def repair(match: re.Match) -> str:
        lines = match.group("body").splitlines()
        kept: List[str] = []
        rescued: List[str] = []
        index = 0
        while index < len(lines):
            line = lines[index]
            if line.lstrip().startswith("![") and "images.unsplash.com/" in line:
                following = index + 1
                if (
                    following < len(lines)
                    and lines[following].strip().startswith("*")
                    and "unsplash.com/" in lines[following].casefold()
                ):
                    block = [line.strip(), lines[following].strip()]
                    index = following
                    rescued.append("\n".join(block))
                else:
                    kept.append(line)
            else:
                kept.append(line)
            index += 1

        if not rescued:
            return match.group(0)
        repaired_fence = (
            match.group("opening")
            + "\n".join(kept).rstrip()
            + "\n"
            + match.group("closing")
        )
        return repaired_fence + "\n\n" + "\n\n".join(rescued)

    return fence_pattern.sub(repair, markdown)


def _protect_inline_literals(markdown: str) -> Tuple[str, Dict[str, str]]:
    """Protect code and URL destinations while normalizing prose punctuation."""
    protected: Dict[str, str] = {}

    def protect_value(value: str) -> str:
        token = f"CODEXINLINE{len(protected)}TOKEN"
        protected[token] = value
        return token

    markdown = re.sub(
        r"(?<!`)`[^`\n]+`(?!`)",
        lambda match: protect_value(match.group(0)),
        markdown,
    )

    destination_pattern = re.compile(
        r"(?P<prefix>!?\[(?:[^\[\]\n]|\[[^\[\]\n]*\])*\]\()"
        r"(?P<destination><[^>\n]*>|[^)\s\n]+(?:\s+[\"'][^\"'\n]*[\"'])?)"
        r"(?P<close>\))"
    )
    markdown = destination_pattern.sub(
        lambda match: (
            match.group("prefix")
            + protect_value(match.group("destination"))
            + match.group("close")
        ),
        markdown,
    )

    return markdown, protected


def _normalize_multiline_image_alts(markdown: str) -> str:
    """Collapse old multiline image descriptions into valid Markdown alt text."""
    pattern = re.compile(
        r"!\[(?P<alt>.*?)\]\("
        r"(?P<destination><https?://[^>\n]+>|https?://[^)\s]+"
        r"(?:\s+[\"'][^\"'\n]*[\"'])?)\)",
        flags=re.DOTALL,
    )

    def replace(match: re.Match) -> str:
        alt = re.sub(r"\s+", " ", match.group("alt")).strip()
        return f"![{alt}]({match.group('destination')})"

    return pattern.sub(replace, markdown)


def clean_article_for_medium(content: str) -> str:
    """Conservatively normalize Markdown while never rewriting fenced code."""
    markdown = _strip_outer_code_fence(content or "")
    markdown = _extract_legacy_unsplash_images_from_fences(markdown)
    markdown, protected = _protect_fenced_code(markdown)
    markdown = _normalize_multiline_image_alts(markdown)
    markdown = _normalize_legacy_kicker(markdown)
    markdown, inline_protected = _protect_inline_literals(markdown)

    cleaned_lines: List[str] = []
    h1_seen = False
    for line in markdown.splitlines():
        stripped = line.strip()
        if re.match(r"^#{4,6}\s+", stripped):
            line = re.sub(r"^\s*#{4,6}\s+", "## ", line)
            stripped = line.strip()
        if re.match(r"^#\s+", stripped):
            if h1_seen:
                line = re.sub(r"^\s*#\s+", "## ", line)
            h1_seen = True
        cleaned_lines.append(line.rstrip())

    markdown = "\n".join(cleaned_lines)
    markdown = re.sub(
        r"\n+#{2,3}\s*(?:Kicker|Accroche)\s*:\s*(?:\n.*)?$",
        "",
        markdown,
        flags=re.IGNORECASE,
    )
    markdown = re.sub(r"(?:^|\n)(?:---[ \t]*\n[ \t]*){2,}", "\n---\n", markdown)
    markdown = re.sub(r"\n{4,}", "\n\n\n", markdown).strip()

    for token, literal in inline_protected.items():
        markdown = markdown.replace(token, literal)
    for token, code in protected.items():
        markdown = markdown.replace(token, code)
    return markdown.strip()


def _is_whitespace(value: Optional[str]) -> bool:
    return not value or not value.strip()


def _single_child(element: ET.Element, tag: str) -> Optional[ET.Element]:
    children = list(element)
    if len(children) != 1 or children[0].tag != tag:
        return None
    if not _is_whitespace(element.text) or not _is_whitespace(children[0].tail):
        return None
    return children[0]


def _copy_inline_content(source: ET.Element, destination: ET.Element) -> None:
    destination.text = source.text
    for child in list(source):
        destination.append(copy.deepcopy(child))


def _omit_unsplash_suffix_from_element(element: ET.Element) -> None:
    """Remove the visible suffix while preserving caption links and formatting."""
    children = list(element)
    if children:
        last_child = children[-1]
        last_child.tail = omit_unsplash_caption_suffix(last_child.tail or "") or None
    else:
        element.text = omit_unsplash_caption_suffix(element.text or "") or None


def _figure_from_image_paragraph(
    paragraph: ET.Element,
    caption_paragraph: Optional[ET.Element] = None,
) -> Optional[ET.Element]:
    children = list(paragraph)
    if not children or children[0].tag != "img" or not _is_whitespace(paragraph.text):
        return None

    image = children[0]
    caption: Optional[ET.Element] = None
    if len(children) == 2 and children[1].tag == "em":
        caption = children[1]
        if not _is_whitespace(image.tail) or not _is_whitespace(caption.tail):
            return None
    elif len(children) == 1 and _is_whitespace(image.tail):
        if caption_paragraph is not None:
            caption = _single_child(caption_paragraph, "em")
            if caption is None:
                return None
    else:
        return None

    figure = ET.Element("figure")
    figure.append(copy.deepcopy(image))
    figure[0].tail = None
    if caption is not None:
        figcaption = ET.SubElement(figure, "figcaption")
        _copy_inline_content(caption, figcaption)
        _omit_unsplash_suffix_from_element(figcaption)
    else:
        alt_text = (image.get("alt") or "").strip()
        if re.search(
            r"\s+-\s+Photo (?:by|de) .+?(?: on Unsplash)?$",
            alt_text,
            flags=re.IGNORECASE,
        ):
            figcaption = ET.SubElement(figure, "figcaption")
            figcaption.text = omit_unsplash_caption_suffix(alt_text)
    return figure


def _convert_image_paragraphs(root: ET.Element) -> None:
    original = list(root)
    rebuilt: List[ET.Element] = []
    index = 0
    while index < len(original):
        current = original[index]
        following = original[index + 1] if index + 1 < len(original) else None
        figure = None
        consumed_caption = False
        if current.tag == "p":
            if (
                following is not None
                and following.tag == "p"
                and len(list(current)) == 1
            ):
                figure = _figure_from_image_paragraph(current, following)
                consumed_caption = figure is not None
            if figure is None:
                figure = _figure_from_image_paragraph(current)
        rebuilt.append(figure if figure is not None else current)
        index += 2 if consumed_caption else 1

    root[:] = rebuilt


def _paragraph_strong_text(paragraph: ET.Element) -> Optional[str]:
    strong = _single_child(paragraph, "strong")
    if strong is None:
        return None
    return "".join(strong.itertext()).strip()


def _normalize_masthead(root: ET.Element, title: str) -> None:
    children = list(root)
    h1_indexes = [index for index, node in enumerate(children) if node.tag == "h1"]

    if not h1_indexes:
        insertion = 0
        while insertion < len(children) and children[insertion].tag == "figure":
            insertion += 1
        title_candidate = insertion
        if (
            title_candidate < len(children)
            and children[title_candidate].tag == "p"
            and _paragraph_strong_text(children[title_candidate])
        ):
            title_candidate += 1

        if (
            title_candidate < len(children)
            and children[title_candidate].tag in {"h2", "h3", "h4", "h5", "h6"}
        ):
            children[title_candidate].tag = "h1"
        else:
            h1 = ET.Element("h1")
            h1.text = normalize_medium_title(title)
            root.insert(title_candidate, h1)
        children = list(root)
        h1_indexes = [
            index for index, node in enumerate(children) if node.tag == "h1"
        ]

    first_index = h1_indexes[0]
    first_h1 = children[first_index]
    first_h1.clear()
    first_h1.tag = "h1"
    first_h1.text = normalize_medium_title(title)

    # Every other H1, including one nested in raw legacy markup, is a body
    # heading and never a second display title.
    for node in root.iter("h1"):
        if node is not first_h1:
            node.tag = "h2"

    if first_index > 0:
        previous = children[first_index - 1]
        strong_text = _paragraph_strong_text(previous) if previous.tag == "p" else None
        if strong_text:
            previous.clear()
            previous.tag = "h2"
            previous.text = strong_text
        elif previous.tag in {"h2", "h3", "h4", "h5", "h6"}:
            previous.tag = "h2"

    if first_index + 1 < len(children):
        following = children[first_index + 1]
        if following.tag in {"h2", "h3", "h4", "h5", "h6"}:
            following.tag = "h2"

    # Medium's documented publishing markup guarantees H1/H2, not H3+.
    for node in root.iter():
        if node.tag in {"h3", "h4", "h5", "h6"}:
            node.tag = "h2"


_MEDIUM_TAGS = {
    "a",
    "blockquote",
    "br",
    "code",
    "em",
    "figcaption",
    "figure",
    "h1",
    "h2",
    "hr",
    "img",
    "li",
    "ol",
    "p",
    "pre",
    "strong",
    "ul",
}
_DROP_WITH_CONTENT = {"script", "style", "iframe", "object", "embed", "svg"}


def _append_element_text(element: ET.Element, value: Optional[str]) -> None:
    if not value:
        return
    children = list(element)
    if children:
        children[-1].tail = (children[-1].tail or "") + value
    else:
        element.text = (element.text or "") + value


def _safe_url(value: str, *, image: bool = False) -> bool:
    candidate = html.unescape(value or "").strip()
    if not candidate:
        return False
    if not image and candidate.startswith("#"):
        return True
    scheme = urlsplit(candidate).scheme.casefold()
    return scheme in ({"http", "https"} if image else {"http", "https", "mailto"})


def _sanitized_attributes(tag: str, attributes: Dict[str, str]) -> Dict[str, str]:
    sanitized: Dict[str, str] = {}
    if tag == "a":
        href = attributes.get("href", "")
        if _safe_url(href):
            sanitized["href"] = href
        if attributes.get("title"):
            sanitized["title"] = attributes["title"]
    elif tag == "img":
        src = attributes.get("src", "")
        if _safe_url(src, image=True):
            sanitized["src"] = src
        for key in ("alt", "title"):
            if attributes.get(key):
                sanitized[key] = attributes[key]
    elif tag == "ol" and re.fullmatch(r"\d+", attributes.get("start", "")):
        sanitized["start"] = attributes["start"]
    elif tag == "code" and re.fullmatch(
        r"language-[A-Za-z0-9_+-]+", attributes.get("class", "")
    ):
        sanitized["class"] = attributes["class"]
    return sanitized


def _copy_sanitized_node(source: ET.Element, destination: ET.Element) -> None:
    if not isinstance(source.tag, str):
        return
    tag = source.tag.casefold()
    tag = {"b": "strong", "i": "em"}.get(tag, tag)
    if tag in {"h3", "h4", "h5", "h6"}:
        tag = "h2"
    if tag in _DROP_WITH_CONTENT:
        return

    if tag in _MEDIUM_TAGS:
        copied = ET.SubElement(
            destination,
            tag,
            _sanitized_attributes(tag, dict(source.attrib)),
        )
        copied.text = source.text
        for child in list(source):
            _copy_sanitized_node(child, copied)
            _append_element_text(copied, child.tail)
        # An image without a safe HTTP(S) source is not renderable.
        if tag == "img" and "src" not in copied.attrib:
            destination.remove(copied)
        return

    # Unwrap harmless unsupported layout tags while keeping their readable text.
    _append_element_text(destination, source.text)
    for child in list(source):
        _copy_sanitized_node(child, destination)
        _append_element_text(destination, child.tail)


def _sanitize_medium_tree(root: ET.Element) -> None:
    sanitized = ET.Element("div")
    sanitized.text = root.text
    for child in list(root):
        _copy_sanitized_node(child, sanitized)
        _append_element_text(sanitized, child.tail)
    root.text = sanitized.text
    root[:] = list(sanitized)


def _assert_medium_tree(root: ET.Element, title: str) -> None:
    h1_nodes = list(root.iter("h1"))
    if len(h1_nodes) != 1:
        raise ValueError(f"Medium renderer expected one H1, found {len(h1_nodes)}")
    if "".join(h1_nodes[0].itertext()).strip() != normalize_medium_title(title):
        raise ValueError("Medium renderer title does not match the API title")
    for node in root.iter():
        if isinstance(node.tag, str) and node.tag not in _MEDIUM_TAGS | {"div"}:
            raise ValueError(f"Medium renderer left unsupported <{node.tag}> markup")
        for attribute in node.attrib:
            if attribute.casefold().startswith("on"):
                raise ValueError("Medium renderer left an event-handler attribute")


def _escape_markdown_masthead(markdown: str, title: str) -> str:
    """Protect generated masthead text from being interpreted as raw HTML."""
    lines = markdown.splitlines()
    in_fence = False
    h1_index: Optional[int] = None
    for index, line in enumerate(lines):
        if re.match(r"^\s*(```|~~~)", line):
            in_fence = not in_fence
            continue
        if not in_fence and re.match(r"^\s*#\s+", line):
            h1_index = index
            break
    if h1_index is None:
        return markdown

    lines[h1_index] = f"# {html.escape(normalize_medium_title(title))}"

    previous = h1_index - 1
    while previous >= 0 and not lines[previous].strip():
        previous -= 1
    if previous >= 0:
        bold = re.match(r"^\s*\*\*(.+)\*\*\s*$", lines[previous])
        heading = re.match(r"^(\s*#{2,6}\s+)(.+)$", lines[previous])
        if bold:
            lines[previous] = f"**{html.escape(clean_heading_text(bold.group(1), 50))}**"
        elif heading:
            lines[previous] = heading.group(1) + html.escape(
                clean_heading_text(heading.group(2), 50)
            )

    following = h1_index + 1
    while following < len(lines) and not lines[following].strip():
        following += 1
    if following < len(lines):
        heading = re.match(r"^(\s*#{2,6}\s+)(.+)$", lines[following])
        if heading:
            lines[following] = heading.group(1) + html.escape(
                clean_heading_text(heading.group(2), 160)
            )
    return "\n".join(lines)


def convert_markdown_to_medium_html(content: str, title: str) -> str:
    """Render a semantic, escaped Medium HTML fragment with one canonical title."""
    cleaned = clean_article_for_medium(content)
    cleaned = _escape_markdown_masthead(cleaned, title)
    fragment = md_lib.markdown(
        cleaned,
        extensions=["fenced_code", "sane_lists"],
        output_format="xhtml",
    )

    try:
        root = ET.fromstring(f"<div>{fragment}</div>")
    except ET.ParseError as exc:
        raise ValueError("Medium renderer rejected malformed raw HTML") from exc

    _sanitize_medium_tree(root)
    _convert_image_paragraphs(root)
    _normalize_masthead(root, title)
    _sanitize_medium_tree(root)
    _assert_medium_tree(root, title)
    return "\n".join(
        ET.tostring(child, encoding="unicode", method="html") for child in root
    )


def build_medium_html(markdown_content: str, title: str) -> str:
    return convert_markdown_to_medium_html(markdown_content, title)
