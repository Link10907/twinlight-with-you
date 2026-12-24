"""Check actual prompt compiler and assembly wiring with synthetic image fixtures."""
from __future__ import annotations
import copy
import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock
from PIL import Image, ImageChops, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import twinlight_core
from twinlight_core import cardgen
from twinlight_core.common import ContractError
from test_art_quality_gate import PERSONA, design_fixture, synthetic_dossier, sha256
from visual_v2_fixtures import design


class StructuredPromptTests(unittest.TestCase):
    def setUp(self):
        self.design = design()
        self.data = {'name': 'TEST', 'summarizer': 'GPT', 'card': {'title': 'PAPER MAKER', 'english_title': 'A CAREFUL BUILDER',
                      'keywords': ['Curiosity', 'Practice'], 'tagline': 'Build one small thing well.', 'reflection': 'Synthetic content only.'}}
        lite = types.ModuleType('twinlight_core.lite'); lite.persona_digest = lambda data: PERSONA
        p = mock.patch.dict(sys.modules, {'twinlight_core.lite': lite}); p.start(); self.addCleanup(p.stop)
        p = mock.patch.object(twinlight_core, 'lite', lite, create=True); p.start(); self.addCleanup(p.stop)

    def test_prototype_carries_the_chosen_scene_and_layers_only_edit_it(self):
        prompts = cardgen.art_prompts({'art_prompt': json.dumps(self.design, ensure_ascii=False)}, canvas=(300, 400))
        subject, scene = self.design['subject'], self.design['scene']
        for value in (subject['species'], subject['pose'], scene['setting'], scene['lighting'], scene['composition']):
            self.assertIn(value, prompts['prototype'])
        for role in ('background', 'subject', 'effects'):
            self.assertIn('Image1 是唯一已审查原型', prompts[role]); self.assertNotIn(scene['setting'], prompts[role])
        for role in ('prototype', 'background', 'subject', 'effects'):
            self.assertIn('300×400', prompts[role])
        for prompt in prompts.values():
            for private in (PERSONA, subject['selection_basis'], self.design['selection_reason']):
                self.assertNotIn(private, prompt)
        self.assertIn('原生 alpha 透明', prompts['subject'])

    def test_structured_brief_does_not_change_persona_content(self):
        before = copy.deepcopy(self.data)
        spec = cardgen.card_spec(self.data, generated_at='2026-10-04T12:00:00Z', art_prompt=json.dumps(self.design))
        self.assertEqual(self.data, before); self.assertEqual(spec['persona_digest'], PERSONA)
        self.assertEqual(spec['generation_status'], 'brief_only')

    def test_wrong_persona_design_cannot_be_used(self):
        self.design['persona_digest'] = 'b' * 64
        with self.assertRaisesRegex(ValueError, 'different person'):
            cardgen.card_spec(self.data, generated_at='2026-10-04', art_prompt=json.dumps(self.design))

    def test_free_text_and_v1_briefs_are_refused(self):
        plain = 'A deliberate handmade paper scene with a calm uncluttered composition.'
        for brief, message in ((plain, 'Free-text'), (json.dumps(design_fixture()), 'Legacy broad briefs')):
            with self.subTest(message=message), self.assertRaisesRegex(ContractError, message):
                cardgen.card_spec(self.data, generated_at='2026-10-04', art_prompt=brief)

    def test_structured_json_length_has_a_bound(self):
        for direction, size in ((design_fixture(), 6500), (self.design, 12500)):
            direction['unused'] = 'A' * size
            with self.subTest(version=direction['version']), self.assertRaisesRegex(ContractError, '超出大小限制'):
                cardgen.card_spec(self.data, generated_at='2026-10-04', art_prompt=json.dumps(direction))


class NativeAssemblyTests(unittest.TestCase):
    def setUp(self):
        StructuredPromptTests.setUp(self)
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.root = Path(temp.name); synthetic_dossier(self.root / 'source')
        self.out = self.root / 'assembled'; self.source = self.root / 'source'
        fonts = (Path('/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc'),
                 Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),
                 Path('/System/Library/Fonts/STHeiti Light.ttc'),
                 Path('C:/Windows/Fonts/msyh.ttc'))
        self.font = next((p for p in fonts if p.is_file()), None)
        if self.font is None: self.skipTest('No test font')
        art = types.ModuleType('twinlight_core.art'); art.validate_layers = lambda *a: {'ok': True, 'test_double': True}
        site = types.ModuleType('twinlight_core.site')
        def opened(path):
            with Image.open(path) as im: return im.convert('RGBA')
        site.native_subject = opened; site.open_card_image = opened; site.ImageChops_safe = ImageChops.difference
        p = mock.patch.dict(sys.modules, {'twinlight_core.art': art, 'twinlight_core.site': site}); p.start(); self.addCleanup(p.stop)
        spec = importlib.util.spec_from_file_location('test_prepare_card_layers', ROOT / 'scripts/prepare_card_layers.py')
        self.module = importlib.util.module_from_spec(spec); spec.loader.exec_module(self.module)

    def prepare(self, **kwargs):
        return self.module.prepare(self.data, self.source / 'background.png', self.source / 'subject.png', self.source / 'effects.png',
                                   self.out, self.font, prototype=self.source / 'prototype.png', art_prompt=json.dumps(self.design), **kwargs)

    def test_actual_assembler_uses_theme_aware_text_and_preserves_raw_bytes(self):
        before = {r: sha256(self.source / (r + '.png')) for r in ('background', 'subject', 'effects')}
        self.prepare()
        for role, digest in before.items():
            self.assertEqual(sha256(self.source / (role + '.png')), digest)
            self.assertEqual(sha256(self.out / (role + '.png')), digest)
        report = json.loads((self.out / 'typography-report.json').read_text())
        for key, value in self.design['typography'].items(): self.assertEqual(report['theme'][key], value)
        self.assertFalse(report['overlap'])
        self.assertTrue((self.out / 'art-direction.json').is_file())

    def test_explicit_nonempty_spirit_is_copied_not_erased(self):
        p = self.source / 'companion.png'; im = Image.new('RGBA', (300, 400)); ImageDraw.Draw(im).ellipse((20, 100, 50, 130), fill='white'); im.save(p)
        self.prepare(spirit=p)
        self.assertEqual(sha256(p), sha256(self.out / 'spirit.png'))

    def test_nonempty_existing_spirit_is_not_silently_overwritten(self):
        self.out.mkdir(); p = self.out / 'spirit.png'; Image.new('RGBA', (300, 400), (1, 2, 3, 255)).save(p); before = sha256(p)
        with self.assertRaisesRegex(ContractError, '已有非空 spirit'): self.prepare()
        self.assertEqual(sha256(p), before)

    def test_mismatched_spirit_canvas_is_rejected_without_resizing(self):
        p = self.source / 'companion.png'; Image.new('RGBA', (600, 800)).save(p)
        with self.assertRaisesRegex(ContractError, 'spirit 必须保留同一逻辑画布'): self.prepare(spirit=p)
        self.assertFalse(self.out.exists())


if __name__ == '__main__':
    unittest.main()
