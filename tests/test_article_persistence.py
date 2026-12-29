from contextlib import ExitStack
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from article_document import ArticleHeadings
from publishers import PublishResult
from tests.test_article_generation import transform_script as script


class ArticlePersistenceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = self.temp.name
        self.video = script.VideoData('video-id', 'Original title', '', '', 120)
        self.niche = {
            'YOUTUBE_CHANNEL_ID': 'channel-id',
            'SOURCE_LANGUAGE': 'en',
            'OUTPUT_LANGUAGES': ['en'],
            'ARTICLES_BASE_DIR': self.directory,
        }
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch('builtins.print'))
        self.stack.enter_context(patch.object(script, 'get_channel_videos', return_value=[self.video]))
        self.stack.enter_context(patch.object(script, 'print_progress_separator'))
        self.generation = self.stack.enter_context(patch.object(script, 'generate_article_from_transcript', return_value='A saved source-backed body.'))
        self.stack.enter_context(patch.object(script, 'get_video_transcript', return_value='Source transcript.'))
        self.stack.enter_context(patch.object(script, 'generate_article_headings', return_value=ArticleHeadings('Article title')))
        self.stack.enter_context(patch.object(script, 'generate_tags', return_value=['Writing']))
        self.stack.enter_context(patch.object(script, 'generate_unsplash_search_queries', return_value=[]))
        self.stack.enter_context(patch.object(script, 'fetch_images_for_article', return_value=[]))
        self.publish = self.stack.enter_context(patch.object(script, 'publish_to_all'))
        self.publish.return_value = {'medium': PublishResult('medium', False, error='Unavailable')}

    def run_niche(self):
        script.process_niche(Mock(), 'custom-niche', self.niche, [])

    def save_pending(self):
        return script.save_article_locally(self.video.id, self.video.title, 'Article title', ['Writing'], 'Saved body.', 'not_published', base_dir=self.directory)

    def test_failure_is_saved_before_publishing_and_retried_without_regeneration(self):
        def failed_publish(*args, **kwargs):
            path = script.check_unpublished_article(self.video.id, self.video.title, self.directory)
            self.assertIsNotNone(path)
            self.assertIn('A saved source-backed body.', Path(path).read_text())
            return {'medium': PublishResult('medium', False, error='Unavailable')}

        self.publish.side_effect = failed_publish
        self.run_niche()
        self.assertIsNotNone(script.check_unpublished_article(self.video.id, self.video.title, self.directory))
        self.publish.side_effect = None
        self.publish.return_value = {'medium': PublishResult('medium', True, url='https://medium.example/story')}
        self.run_niche()
        self.assertEqual(self.generation.call_count, 1)
        self.assertEqual(self.publish.call_count, 2)
        path = script.check_article_exists(self.video.id, self.video.title, self.directory)
        self.assertIsNotNone(path)
        self.assertIn('medium_url: https://medium.example/story', Path(path).read_text())
        self.assertIsNone(script.check_unpublished_article(self.video.id, self.video.title, self.directory))
        self.run_niche()
        self.assertEqual(self.publish.call_count, 2)

    def test_legacy_pending_filename_is_retried(self):
        path = Path(self.save_pending())
        legacy = Path(self.directory) / 'video-id_notpublishedOriginal title.md'
        path.rename(legacy)
        self.run_niche()
        self.publish.assert_called_once()
        self.generation.assert_not_called()
        self.assertTrue(legacy.exists())

    def test_recorded_success_repairs_a_failed_rename_without_reposting(self):
        path = self.save_pending()
        script.update_article_medium_url(path, 'https://medium.example/story')
        self.run_niche()
        self.publish.assert_not_called()
        self.generation.assert_not_called()
        self.assertIsNotNone(script.check_article_exists(self.video.id, self.video.title, self.directory))

    def test_metadata_update_failure_does_not_regenerate_or_repost_in_same_run(self):
        self.save_pending()
        self.publish.return_value = {'medium': PublishResult('medium', True, url='https://medium.example/story')}
        with patch.object(script, 'update_article_medium_url', return_value=False):
            self.run_niche()
        self.publish.assert_called_once()
        self.generation.assert_not_called()

    def test_invalid_pending_article_is_preserved_without_regeneration(self):
        path = Path(self.save_pending())
        path.write_text('Unparseable saved content')
        self.run_niche()
        self.publish.assert_not_called()
        self.generation.assert_not_called()
        self.assertEqual(path.read_text(), 'Unparseable saved content')

    def test_local_save_failure_prevents_a_remote_post(self):
        with patch.object(script, 'save_article_locally', side_effect=OSError('Disk full')):
            self.run_niche()
        self.publish.assert_not_called()

    def test_custom_niche_keeps_output_languages_in_distinct_directories(self):
        script.save_article_locally(self.video.id, self.video.title, 'English article', [], 'English body.', 'https://medium.example/english', base_dir=self.directory)
        self.niche['OUTPUT_LANGUAGES'] = ['en', 'fr']
        self.run_niche()
        self.assertEqual(self.publish.call_count, 1)
        self.assertEqual(self.publish.call_args.kwargs['output_language'], 'fr')
        self.assertIsNotNone(script.check_unpublished_article(self.video.id, self.video.title, str(Path(self.directory) / 'fr')))


if __name__ == '__main__':
    unittest.main()
