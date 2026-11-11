import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import audit


class AuditTests(unittest.TestCase):
    def test_comparison_detects_missing_and_changed_modules(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, runtime = Path(tmp) / 'src', Path(tmp) / 'runtime'
            source.mkdir(); runtime.mkdir()
            for root in (source, runtime):
                (root / 'same.py').write_text('same')
            (source / 'changed.py').write_text('old')
            (runtime / 'changed.py').write_text('new')
            (source / 'missing.py').write_text('source only')
            (runtime / 'hotfix.py').write_text('runtime only')
            result = audit.compare(source, runtime)
            self.assertEqual(result['different'], ['changed.py'])
            self.assertEqual(result['source_only'], ['missing.py'])
            self.assertEqual(result['runtime_only'], ['hotfix.py'])
            self.assertEqual(result['identical_count'], 1)

    def test_clean_git_does_not_certify_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(audit, 'git', side_effect=['abc', '', 'main']):
                result = audit.audit(Path(tmp))
            self.assertFalse(result['release_ready'])
            self.assertIn('runtime_not_compared', result['blockers'])
            self.assertIn('physical_acceptance_required', result['blockers'])

    def test_corrupt_git_and_missing_asset_are_explicit(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(audit, 'git', return_value=None):
                result = audit.audit(Path(tmp), assets=[Path(tmp) / 'missing.js'])
            self.assertIsNone(result['dirty'])
            self.assertIn('git_unreadable', result['blockers'])
            self.assertIn('external_asset_missing', result['blockers'])

    def test_inventory_does_not_execute_code_or_include_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'module.py').write_text('raise RuntimeError("do not import")')
            (root / '.env').write_text('PASSWORD=private')
            result = audit.inventory(root)
            self.assertEqual(list(result), ['module.py'])
            self.assertEqual(len(result['module.py']), 64)


if __name__ == '__main__':
    unittest.main()
