import unittest
from unittest.mock import Mock, patch

from publishers import MediumPublisher, normalize_medium_tags


class MediumPublisherTest(unittest.TestCase):
    @patch("publishers.requests.post")
    @patch("publishers.requests.get")
    def test_payload_uses_html_and_mediums_first_three_tags(
            self,
            mock_get: Mock,
            mock_post: Mock,
    ) -> None:
        mock_get.return_value.raise_for_status.return_value = None
        mock_get.return_value.json.return_value = {"data": {"id": "author-id"}}
        mock_post.return_value.raise_for_status.return_value = None
        mock_post.return_value.json.return_value = {
            "data": {"url": "https://medium.example/story"}
        }
        converter = Mock(return_value="<h1>A clean title</h1><p>Body</p>")
        publisher = MediumPublisher(
            {
                "MEDIUM_ACCESS_TOKEN": "test-token",
                "PUBLISH_STATUS": "draft",
                "POST_TO_PUBLICATION": False,
            },
            converter,
        )

        result = publisher.publish(
            title="A clean title",
            content="# A clean title\n\nBody",
            tags=["Python", "Engineering", "Tools", "Ignored"],
            output_language="en",
            niche="tech",
        )

        self.assertTrue(result.success)
        payload = mock_post.call_args.kwargs["json"]
        self.assertEqual(payload["tags"], ["Python", "Engineering", "Tools"])
        self.assertEqual(payload["publishStatus"], "draft")
        self.assertEqual(payload["contentFormat"], "html")
        converter.assert_called_once_with("# A clean title\n\nBody", "A clean title")

    def test_topics_are_unique_valid_and_padded_for_legacy_articles(self):
        tags = normalize_medium_tags(
            ["#Python", "python", "x" * 26, None, "Engineering"], "en", "tech"
        )
        self.assertEqual(tags, ["Python", "Engineering", "Programming", "Software Development", "Coding"])


if __name__ == "__main__":
    unittest.main()
