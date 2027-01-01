import importlib.util
import tempfile
import unittest
import zipfile
from pathlib import Path


path = Path(__file__).resolve().parents[1] / '.github/scripts/aab_sentry_uuid.py'
spec = importlib.util.spec_from_file_location('aab_sentry_uuid', path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class BundleSentryUuidTest(unittest.TestCase):
    def bundle(self, entries):
        tmp = tempfile.NamedTemporaryFile(suffix='.aab', delete=False)
        tmp.close()
        self.addCleanup(Path(tmp.name).unlink)
        with zipfile.ZipFile(tmp.name, 'w') as archive:
            for name, value in entries:
                archive.writestr(name, value)
        return tmp.name

    def test_reads_embedded_uuid(self):
        path = self.bundle([('base/root/sentry-debug-meta.properties',
                             'io.sentry.ProguardUuids=12345678-1234-4234-8234-123456789abc\n')])
        self.assertEqual(module.bundle_uuid(path), '12345678-1234-4234-8234-123456789abc')

    def test_rejects_missing_ambiguous_or_invalid_uuid(self):
        prop = 'base/root/sentry-debug-meta.properties'
        cases = [[], [(prop, 'io.sentry.ProguardUuids=bad')],
                 [(prop, 'io.sentry.ProguardUuids=12345678-1234-4234-8234-123456789abc\nio.sentry.ProguardUuids=12345678-1234-4234-8234-123456789abc')],
                 [(prop, ''), ('other/sentry-debug-meta.properties', '')]]
        for entries in cases:
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                module.bundle_uuid(self.bundle(entries))


if __name__ == '__main__':
    unittest.main()
