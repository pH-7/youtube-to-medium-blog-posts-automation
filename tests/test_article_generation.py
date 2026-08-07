import importlib.util
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, mock_open, patch


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "transform-youtube-videos-to-medium-posts.py"
SPEC = importlib.util.spec_from_file_location("transform_script", SCRIPT_PATH)
transform_script = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
with patch(
    "builtins.open",
    mock_open(
        read_data=json.dumps(
            {"OPENAI_API_KEY": "test-key", "OPENAI_MODEL": "gpt-4.1"}
        )
    ),
):
    SPEC.loader.exec_module(transform_script)


class ArticleGenerationTest(unittest.TestCase):
    def test_completion_rejects_partial_model_output(self) -> None:
        response = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    finish_reason="length",
                    message=SimpleNamespace(content="Partial", refusal=None),
                )
            ]
        )

        with self.assertRaisesRegex(ValueError, "may be incomplete"):
            transform_script._completion_content(response, "the draft")

    def test_editorial_brief_verifies_each_evidence_excerpt(self) -> None:
        source = {
            "E01": "The opening explains why the first constraint matters.",
            "E02": "The later example shows the process in practice.",
        }
        brief = {
            "thesis": "Constraints improve the process.",
            "reader_problem": "The process lacks a clear boundary.",
            "key_points": [
                {
                    "point": "The first constraint matters.",
                    "source_excerpt": "why the first constraint matters",
                    "source_id": "E01",
                }
            ],
            "source_examples": [
                {
                    "detail": "A practical example appears later.",
                    "source_excerpt": "shows the process in practice",
                    "source_id": "E02",
                }
            ],
            "voice_markers": ["direct"],
            "repetitions_to_cut": ["restated premise"],
            "uncertainties": ["exact timing"],
            "excerpt_coverage": [
                {"source_id": "E01", "summary": "Constraint", "relevant": True},
                {"source_id": "E02", "summary": "Example", "relevant": True},
            ],
        }

        parsed = transform_script._parse_editorial_brief(
            json.dumps(brief),
            source,
        )

        self.assertEqual(parsed["thesis"], brief["thesis"])

        brief["key_points"][0]["source_excerpt"] = "words absent from source"
        with self.assertRaisesRegex(ValueError, "not verbatim"):
            transform_script._parse_editorial_brief(json.dumps(brief), source)

    def test_quality_notes_detect_repeated_paragraphs(self) -> None:
        paragraph = "A concrete paragraph with enough words to count as useful prose."
        notes = transform_script._draft_quality_notes(
            f"{paragraph}\n\n{paragraph}\n\n" + ("More supported detail. " * 260)
        )

        self.assertIn("the draft repeats a paragraph", notes)

    def test_article_prompt_is_source_backed_and_body_only(self) -> None:
        prompt = transform_script._build_article_prompt(
            "[E01]\nA concrete source detail.",
            {},
            "Video title",
            "Video description",
            "en",
            "en",
            "tech",
            700,
            1200,
            "Close with [the project](https://example.test).",
        )

        self.assertIn("Ground every factual claim", prompt)
        self.assertIn("Aim for 700 to 1,200 words", prompt)
        self.assertIn("Return Markdown body only", prompt)
        self.assertIn("https://example.test", prompt)
        self.assertNotIn("PREFERRED STRUCTURES", prompt)
        self.assertNotIn("Never use these words", prompt)

    def test_article_generation_uses_duration_tuned_context_and_length_budgets(self) -> None:
        cases = (
            (0, (61_200, 4500, 800, 1400)),
            (
                transform_script.SHORT_VIDEO_DURATION + 1,
                (153_000, 6000, 1200, 1900),
            ),
            (
                transform_script.MEDIUM_VIDEO_DURATION,
                (153_000, 6000, 1200, 1900),
            ),
            (
                transform_script.MEDIUM_VIDEO_DURATION + 1,
                (153_000, 6500, 1600, 2400),
            ),
            (
                transform_script.LONG_VIDEO_DURATION + 1,
                (306_000, 7500, 1800, 2600),
            ),
            (
                transform_script.VERY_LONG_VIDEO_DURATION + 1,
                (459_000, 9000, 2200, 3200),
            ),
        )

        for duration, expected_limits in cases:
            with self.subTest(duration=duration):
                self.assertEqual(
                    transform_script._article_generation_limits(duration),
                    expected_limits,
                )

    def test_optional_editorial_stages_fall_back_to_the_complete_draft(self) -> None:
        draft_response = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    finish_reason="stop",
                    message=SimpleNamespace(
                        content="A complete source-backed draft.",
                        refusal=None,
                    ),
                )
            ]
        )
        client = Mock()
        client.chat.completions.create.side_effect = [
            RuntimeError("brief unavailable"),
            draft_response,
            RuntimeError("revision unavailable"),
        ]

        with patch.object(transform_script.openai, "OpenAI", return_value=client):
            with patch("builtins.print"):
                article = transform_script.generate_article_from_transcript(
                    "A concrete source transcript.",
                    "Video title",
                    source_language="en",
                    output_language="en",
                    niche="tech",
                )

        self.assertEqual(article, "A complete source-backed draft.")
        self.assertEqual(client.chat.completions.create.call_count, 3)


if __name__ == "__main__":
    unittest.main()
