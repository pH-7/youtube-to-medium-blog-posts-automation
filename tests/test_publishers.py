import unittest
from unittest.mock import Mock, patch

from publishers import MediumPublisher, build_publishers, normalize_medium_tags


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
        self.assertEqual(mock_post.call_args.kwargs["timeout"], 30)
        self.assertEqual(mock_get.call_args.kwargs["timeout"], 30)
        converter.assert_called_once_with("# A clean title\n\nBody", "A clean title")

    def test_topics_are_unique_valid_and_padded_for_legacy_articles(self):
        tags = normalize_medium_tags(
            ["#Python", "python", "x" * 26, None, "Engineering"], "en", "tech"
        )
        self.assertEqual(tags, ["Python", "Engineering", "Programming", "Software Development", "Coding"])

    def test_explicit_empty_platforms_disables_publishing(self):
        self.assertEqual(build_publishers({"PUBLISH_PLATFORMS": [], "MEDIUM_ACCESS_TOKEN": "test-token"}, Mock()), [])

    def test_missing_platforms_preserves_medium_default(self):
        self.assertEqual(len(build_publishers({"MEDIUM_ACCESS_TOKEN": "test-token"}, Mock())), 1)

    def test_invalid_platform_configuration_is_rejected(self):
        for value in (None, "medium", [1]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                build_publishers({"PUBLISH_PLATFORMS": value}, Mock())

    @patch("publishers.requests.post")
    @patch("publishers.requests.get")
    def test_publication_request_has_a_timeout(self, mock_get, mock_post):
        mock_post.return_value.json.return_value = {"data": {"url": "https://medium.example/story"}}
        publisher = MediumPublisher({"MEDIUM_ACCESS_TOKEN": "test-token", "POST_TO_PUBLICATION": True, "MEDIUM_TECH_PUBLICATION_ID": "publication-id"}, Mock(return_value="<p>Body</p>"))
        result = publisher.publish(title="Title", content="Body", tags=[], output_language="en", niche="tech")
        self.assertTrue(result.success)
        mock_get.assert_not_called()
        self.assertEqual(mock_post.call_args.kwargs["timeout"], 30)


if __name__ == "__main__":
    unittest.main()
