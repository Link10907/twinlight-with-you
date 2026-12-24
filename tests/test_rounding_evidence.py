"""Synthetic contracts for display sampling; these are not real image-tool results."""
import json
import tempfile
import unittest
from pathlib import Path
from PIL import Image, ImageChops, ImageFilter, ImageOps

from visual_v2_fixtures import (PERSONA, change_call, minimal_embedded, plan, recorded_call, return_image,
                                review_card, reviewed_prototype, save, shown)
from twinlight_core.art_quality import check_evidence, sha256
from twinlight_core.canvas_mapping import compose_layers
from twinlight_core.embedded_card import audit_embedding


class RoundingEvidenceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.layers = reviewed_prototype(self.root)
        # Only synthetic test imagery is resized here to simulate provider rounding.
        rounded = self.root / 'rounded.png'
        with Image.open(self.root / 'subject.png') as image:
            image.resize((601, 799)).save(rounded)
        plan(self.root, 'layers')
        for role in ('background', 'subject', 'effects'):
            return_image(self.root, role, rounded if role == 'subject' else None)
        images = {role: Image.open(self.root / filename).convert('RGBA')
                  for role, filename in self.read('layers.json')['assets'].items()}
        alpha = images['subject'].getchannel('A')
        edge = ImageChops.difference(alpha.filter(ImageFilter.MaxFilter(5)), alpha.filter(ImageFilter.MinFilter(5)))
        images['lineart'] = ImageOps.invert(edge).convert('RGBA')
        images['lineart'].save(self.root / 'lineart.png')
        manifest = self.read('layers.json')
        compose_layers(manifest, images).save(self.root / 'composite.png')
        compose_layers(manifest, images, include_text=True).save(self.root / 'front.png')
        review_card(self.root)

    def read(self, name):
        return json.loads((self.root / name).read_text())

    def gate(self):
        return check_evidence(self.layers, PERSONA, **shown(self.root, 'final'))

    def refused(self, code):
        report = self.gate()
        self.assertFalse(report['ok'])
        self.assertEqual(report['errors'][0]['code'], code, report)

    def test_full_evidence_and_embedded_bytes_keep_original_native_image(self):
        original = (self.root / 'subject.png').read_bytes()
        self.assertTrue(self.gate()['ok'], self.gate())
        report = audit_embedding(minimal_embedded(self.root), self.layers, PERSONA)
        self.assertTrue(report['ok'], report)
        self.assertEqual((self.root / 'subject.png').read_bytes(), original)
        self.assertEqual(report['canvas'], [600,800])

    def test_actual_response_dimensions_cannot_be_relabeled_as_requested(self):
        change_call(self.root, 'subject', lambda call: call['response'].update(canvas=[600, 800]))
        self.refused('returned_canvas')

    def test_rounding_exception_requires_real_native_edit_request(self):
        change_call(self.root, 'subject', lambda call: call['request'].update(operation='image_generation'))
        self.refused('dispatch_changed')
        # Even when the pre-call record and the run ledger agree that nothing was
        # edited, one pixel of difference is still not covered by the exception.
        _, call = recorded_call(self.root, 'subject')
        dispatched = self.root / call['request']['dispatch']['file']
        before = sha256(dispatched)
        save(dispatched, {**json.loads(dispatched.read_text()), 'operation': 'image_generation'})
        ledger = self.root / 'synthetic-run' / 'production-attempts.json'
        ledger.write_text(ledger.read_text().replace(before, sha256(dispatched)))
        change_call(self.root, 'subject', lambda call: call['request']['dispatch'].update(sha256=sha256(dispatched)))
        self.refused('canvas_mismatch')

    def test_without_explicit_mapping_mismatch_still_fails(self):
        manifest = self.read('layers.json')
        manifest.pop('canvas_mapping')
        save(self.layers, manifest)
        report = self.gate()
        self.assertFalse(report['ok'])
        self.assertIn('same canvas unless explicit native rounding mapping', report['errors'][0]['message'])


if __name__ == '__main__':
    unittest.main()
