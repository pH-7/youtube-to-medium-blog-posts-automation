from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / 'transform-youtube-videos-to-medium-posts.py'


class CommandLineTest(unittest.TestCase):
    def test_help_works_without_config_or_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run([sys.executable, str(SCRIPT), '--help'], cwd=directory, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('--make-book', result.stdout)

    def test_missing_config_provides_setup_instructions(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run([sys.executable, str(SCRIPT), '--list-topics'], cwd=directory, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 2)
        self.assertIn('Copy example.config.json', result.stderr)
        self.assertNotIn('Traceback', result.stderr)
