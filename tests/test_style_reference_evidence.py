"""The collector quality anchor must reach the recorded image request, not just a prompt."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from visual_v2_fixtures import PERSONA, change_call, ref, reviewed_prototype, save
from twinlight_core.art_quality import check_evidence
from twinlight_core.visual_contract import DEFAULT_STYLE


class StyleReferenceEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.layers = reviewed_prototype(self.root, DEFAULT_STYLE)
        self.staged = self.root / 'references' / (DEFAULT_STYLE + '-1.png')

    def update_call(self, change):
        change_call(self.root, 'prototype', lambda call: change(call['request']))

    def test_actual_reference_attachments_are_checked(self):
        report = check_evidence(self.layers, PERSONA, stage='prototype')
        self.assertTrue(report['ok'], report)
        self.assertTrue(any(key.endswith('references/' + self.staged.name) for key in report['inputs_sha256']))

    def test_hash_mentions_without_image_attachments_do_not_pass(self):
        self.update_call(lambda request: request.pop('reference_images'))
        report = check_evidence(self.layers, PERSONA, stage='prototype')
        self.assertFalse(report['ok'])
        self.assertEqual(report['errors'][0]['code'], 'style_reference_missing')

    def test_reference_cannot_be_recorded_as_persona_or_composition(self):
        self.update_call(lambda request: request['reference_images'][0].update(purpose='composition'))
        report = check_evidence(self.layers, PERSONA, stage='prototype')
        self.assertFalse(report['ok'])
        self.assertEqual(report['errors'][0]['code'], 'style_reference_missing')

    def test_replaced_staged_reference_invalidates_the_request(self):
        self.staged.write_bytes((self.root / 'prototype.png').read_bytes())
        report = check_evidence(self.layers, PERSONA, stage='prototype')
        self.assertFalse(report['ok'])
        self.assertEqual(report['errors'][0]['code'], 'hash_mismatch')

    def test_style_example_cannot_be_delivered_as_new_personal_art(self):
        path = self.root / 'prototype.png'
        shutil.copyfile(self.staged, path)
        evidence = json.loads((self.root / 'art-evidence.json').read_text())
        evidence['images']['prototype'].update(ref(path))
        save(self.root / 'art-evidence.json', evidence)
        report = check_evidence(self.layers, PERSONA, stage='prototype')
        self.assertFalse(report['ok'])
        self.assertEqual(report['errors'][0]['code'], 'style_reference_reused')


if __name__ == '__main__':
    unittest.main()
