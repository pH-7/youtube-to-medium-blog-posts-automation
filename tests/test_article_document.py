import re
import unittest

from article_document import (
    ArticleHeadings,
    build_medium_html,
    clean_article_for_medium,
    compose_article_markdown,
    insert_image_blocks,
    normalize_medium_title,
    omit_unsplash_caption_suffix,
    parse_article_headings,
    select_transcript_context,
)


class ArticleHeadingsTest(unittest.TestCase):
    def test_parses_structured_headings(self) -> None:
        headings = parse_article_headings(
            '{"kicker":"Engineering habits","title":"A Routine That Travels",'
            '"subtitle":"Why changing context need not break a useful practice"}',
            fallback_title="Original video title",
        )

        self.assertEqual(headings.kicker, "Engineering habits")
        self.assertEqual(headings.title, "A Routine That Travels")
        self.assertEqual(
            headings.subtitle,
            "Why changing context need not break a useful practice",
        )

    def test_recovers_legacy_labeled_output(self) -> None:
        headings = parse_article_headings(
            """**Title:**
How to Keep a Useful Routine

### H3 Subtitle:
Consistency matters more than perfection

**Kicker:**
Consistent practice""",
            fallback_title="Fallback",
        )

        self.assertEqual(headings.title, "How to Keep a Useful Routine")
        self.assertEqual(headings.subtitle, "Consistency matters more than perfection")
        self.assertEqual(headings.kicker, "Consistent practice")

    def test_composition_replaces_the_model_masthead_once(self) -> None:
        body = """**Old kicker**

# Old title

### Old subtitle

Opening paragraph.

## Useful section

Supported detail.
"""
        headings = ArticleHeadings(
            title="The Canonical Title",
            subtitle="A subtitle that adds context",
            kicker="Practical habits",
        )

        article = compose_article_markdown(body, headings)

        self.assertEqual(
            re.findall(r"^#\s+.+$", article, re.MULTILINE),
            ["# The Canonical Title"],
        )
        self.assertNotIn("Old title", article)
        self.assertLess(article.index("**Practical habits**"), article.index("# The"))
        self.assertLess(article.index("# The"), article.index("### A subtitle"))

    def test_accidental_body_h1_is_demoted(self) -> None:
        article = compose_article_markdown(
            "Opening.\n\n# Body heading\n\nMore detail.",
            ArticleHeadings(title="Canonical"),
        )

        self.assertIn("## Body heading", article)
        self.assertEqual(article.count("# Canonical"), 1)

    def test_unbroken_title_respects_mediums_character_limit(self) -> None:
        title = normalize_medium_title("A" * 140)

        self.assertEqual(len(title), 100)

    def test_unsplash_suffix_removal_preserves_credit_and_link(self) -> None:
        caption = (
            "A focused workspace - Photo by "
            "[Alex](https://unsplash.com/@alex?utm_source=publisher) on Unsplash"
        )

        cleaned = omit_unsplash_caption_suffix(caption)

        self.assertEqual(
            cleaned,
            "A focused workspace - Photo by "
            "[Alex](https://unsplash.com/@alex?utm_source=publisher)",
        )


class TranscriptSelectionTest(unittest.TestCase):
    def test_short_transcript_has_a_traceable_source_id(self) -> None:
        context = select_transcript_context("A complete short transcript.", 1000)

        self.assertEqual(context.text, "[E01]\nA complete short transcript.")
        self.assertEqual(context.excerpts[0].source_id, "E01")

    def test_long_transcript_is_sampled_from_start_to_finish(self) -> None:
        transcript = " ".join(f"word{i:05d}" for i in range(20_000))
        context = select_transcript_context(transcript, max_chars=12_000, section_count=6)

        self.assertEqual(len(context.excerpts), 6)
        self.assertIn("word00000", context.text)
        self.assertRegex(context.text, r"word19\d{3}")
        self.assertLessEqual(len(context.text), 12_000)
        self.assertEqual(context.excerpts[0].source_id, "E01")
        self.assertEqual(context.excerpts[-1].source_id, "E06")


class MediumRenderingTest(unittest.TestCase):
    def test_renders_one_supported_masthead_and_a_semantic_figure(self) -> None:
        markdown = """![A & B](https://example.test/image.jpg?x=1&y=2 "A title")
*A caption with [credit](https://example.test/photographer)*

**Engineering practice**

# Draft title

### A subtitle that adds context

Opening with useful context.

## Section

More body.
"""

        rendered = build_medium_html(markdown, "R&D <Reliable>")

        self.assertEqual(rendered.count("<h1>"), 1)
        self.assertIn("<h1>R&amp;D &lt;Reliable&gt;</h1>", rendered)
        self.assertNotRegex(rendered, r"<h[3-6][ >]")
        self.assertRegex(
            rendered,
            r"</figure>\s*<h2>Engineering practice</h2>\s*"
            r"<h1>R&amp;D &lt;Reliable&gt;</h1>\s*"
            r"<h2>A subtitle that adds context</h2>",
        )
        self.assertIn("<figcaption>A caption with", rendered)
        self.assertIn('src="https://example.test/image.jpg?x=1&amp;y=2"', rendered)

    def test_renderer_escapes_masthead_and_removes_unsafe_markup(self) -> None:
        markdown = """# Draft

### Context

<script>alert('x')</script>

<div onclick="run()">Readable body</div>
"""

        rendered = build_medium_html(markdown, "A <safe> title")

        self.assertIn("<h1>A &lt;safe&gt; title</h1>", rendered)
        self.assertNotIn("script", rendered)
        self.assertNotIn("onclick", rendered)
        self.assertIn("Readable body", rendered)

    def test_cleaner_preserves_code_and_link_destinations(self) -> None:
        markdown = """# Title

```python
print("# value")
```

Read [the source](https://example.test/a#fragment).
"""

        cleaned = clean_article_for_medium(markdown)

        self.assertIn('print("# value")', cleaned)
        self.assertIn("https://example.test/a#fragment", cleaned)

    def test_cleaner_preserves_reader_text_that_starts_with_a_hash(self) -> None:
        markdown = "# Title\n\nA paragraph containing #topic as source text."

        cleaned = clean_article_for_medium(markdown)

        self.assertIn("#topic", cleaned)

    def test_cleaner_preserves_a_quote_attribution_marker(self) -> None:
        markdown = "# Title\n\n> *A sourced quotation.*\n>\n> — Speaker"

        cleaned = clean_article_for_medium(markdown)

        self.assertIn("> — Speaker", cleaned)

    def test_cleaner_preserves_editorial_em_dashes(self) -> None:
        markdown = "# Title\n\nA precise point — with its original punctuation."

        cleaned = clean_article_for_medium(markdown)

        self.assertIn("point — with", cleaned)

    def test_renderer_keeps_a_bare_youtube_url_for_medium_embedding(self) -> None:
        markdown = "# Title\n\nhttps://www.youtube.com/watch?v=video123"

        rendered = build_medium_html(markdown, "Title")

        self.assertIn(
            "<p>https://www.youtube.com/watch?v=video123</p>",
            rendered,
        )

    def test_renderer_omits_unsplash_suffix_but_keeps_photo_credit(self) -> None:
        markdown = """![Workspace](https://images.example.test/workspace.jpg)
*A focused workspace - Photo by [Alex](https://unsplash.com/@alex) on Unsplash*

# Title

Body.
"""

        rendered = build_medium_html(markdown, "Title")

        self.assertNotIn("on Unsplash", rendered)
        self.assertIn("Photo by", rendered)
        self.assertIn('href="https://unsplash.com/@alex"', rendered)
        self.assertIn(">Alex</a>", rendered)

    def test_image_insertion_does_not_split_lists_or_code(self) -> None:
        body = """# Title

Opening paragraph.

- first item
- second item

```python
print('kept together')
```

Closing paragraph.
"""
        result = insert_image_blocks(
            body,
            ["![Cover](https://example.test/cover.jpg)",
             "![Inside](https://example.test/inside.jpg)"],
        )

        self.assertTrue(result.startswith("![Cover]"))
        self.assertIn("- first item\n- second item", result)
        self.assertIn("```python\nprint('kept together')\n```", result)


if __name__ == "__main__":
    unittest.main()
