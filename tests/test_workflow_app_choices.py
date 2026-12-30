import unittest
from pathlib import Path

import yaml


class WorkflowAppChoicesTest(unittest.TestCase):
    def test_app_dispatch_choices_are_alphabetical(self):
        workflows = Path(__file__).resolve().parents[1] / '.github' / 'workflows'
        for path in sorted(workflows.glob('*.yml')):
            with self.subTest(workflow=path.name):
                workflow = yaml.safe_load(path.read_text())
                dispatch = workflow.get(True, {}).get('workflow_dispatch') or {}
                app = dispatch.get('inputs', {}).get('app', {})
                if app.get('type') != 'choice':
                    continue
                options = app['options']
                self.assertEqual(options, sorted(options, key=str.casefold))
                self.assertEqual(len(options), len(set(options)))
                self.assertIn(app['default'], options)
