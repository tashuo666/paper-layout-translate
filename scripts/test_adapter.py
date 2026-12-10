"""Regression checks for real PDF output and the adapter's failure boundaries.
Run in the skill .venv after preparing/translating the bundled synthetic demo.
"""
from __future__ import annotations

import argparse
import contextlib
import copy
import io
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

import pymupdf
import paper_translate as adapter

ROOT = None


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        self.source = [{"id": adapter.segment_id("A useful sentence {v1}."),
                        "source": "A useful sentence {v1}."}]
        self.valid = {"segments": [{"id": self.source[0]["id"],
                                    "translation": "一句有用的话 {v1}。"}]}

    def test_missing_translation_refused(self):
        with self.assertRaisesRegex(ValueError, "Missing"):
            adapter.validate_translations(self.source, {"segments": []})

    def test_damaged_placeholder_refused(self):
        broken = copy.deepcopy(self.valid)
        broken["segments"][0]["translation"] = "一句有用的话。"
        with self.assertRaisesRegex(ValueError, "placeholder mismatch"):
            adapter.validate_translations(self.source, broken)

    def test_duplicate_id_refused(self):
        broken = copy.deepcopy(self.valid)
        broken["segments"].append(broken["segments"][0])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            adapter.validate_translations(self.source, broken)

    def test_whitespace_is_not_translation(self):
        broken = copy.deepcopy(self.valid)
        broken["segments"][0]["translation"] = self.source[0]["source"] + " \n"
        with self.assertRaisesRegex(ValueError, "Unchanged source"):
            adapter.validate_translations(self.source, broken)

    def test_explicit_original_code_accepted(self):
        source = [{"id": adapter.segment_id("A"), "source": "A"}]
        result = adapter.validate_translations(source, {"segments": [
            {"id": source[0]["id"], "translation": "A", "keep_original": True}]})
        self.assertEqual(result[source[0]["id"]], "A")

    def test_page_range_bounds(self):
        for pages in ("0", "3", "2-1", "1-3", "1;2"):
            with self.subTest(pages=pages), self.assertRaises(ValueError):
                adapter.select_pages(pages, 2)
        self.assertEqual(adapter.select_pages("2,1-2", 2), [1, 2])

    def test_render_callback_records_missing(self):
        translator = adapter.make_translator("render", {})
        with self.assertRaises(ValueError):
            translator.do_translate("An uncollected sentence.")
        self.assertEqual(len(translator.missing), 1)


class RealPdfTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.input = ROOT / "demo.pdf"
        cls.job = ROOT / "demo-job"
        cls.result = adapter.load_json(cls.job / "result.json")
        cls.segments = adapter.load_json(cls.job / "segments.json")["segments"]
        cls.translations = adapter.load_json(cls.job / "translations.json")

    def test_actual_translated_pdf(self):
        with pymupdf.open(self.result["mono_pdf_path"]) as document:
            self.assertEqual(document.page_count, 2)
            self.assertIn("科研报告", document[0].get_text())
            self.assertTrue(document[0].search_for("引言"))
            self.assertIn("0.91", document[1].get_text())
            self.assertIn("0.95", document[1].get_text())
        self.assertTrue(adapter.load_json(self.job / "qa.json")["automated_checks_passed"])

    def test_original_unchanged(self):
        manifest = adapter.load_json(self.job / "manifest.json")
        self.assertEqual(adapter.file_hash(self.input), manifest["sha256"])

    def test_formula_crop_and_image_preserved(self):
        with pymupdf.open(self.input) as source, pymupdf.open(self.result["mono_pdf_path"]) as target:
            for clip in (pymupdf.Rect(75, 510, 280, 540), pymupdf.Rect(70, 595, 280, 625)):
                original = source[0].get_pixmap(clip=clip, alpha=False)
                translated = target[0].get_pixmap(clip=clip, alpha=False)
                self.assertEqual(original.samples, translated.samples)
            original = sorted(info["digest"].hex() for info in source[0].get_image_info(hashes=True))
            translated = sorted(info["digest"].hex() for info in target[0].get_image_info(hashes=True))
            self.assertEqual(original, translated)

    def test_real_exported_placeholder_and_missing_refused(self):
        original_result = (self.job / "result.json").read_bytes()
        for kind in ("missing", "placeholder"):
            broken = copy.deepcopy(self.translations)
            if kind == "missing":
                broken["segments"].pop()
                expected_error = "Missing"
            else:
                entry = next(item for item in broken["segments"] if "{v1}" in item["translation"])
                entry["translation"] = entry["translation"].replace("{v1}", "", 1)
                expected_error = "placeholder mismatch"
            path = self.job / ("invalid-" + kind + ".json")
            adapter.save_json(path, broken)
            with self.assertRaisesRegex(ValueError, expected_error):
                adapter.render(SimpleNamespace(job=str(self.job), translations=str(path)))
            self.assertEqual((self.job / "result.json").read_bytes(), original_result)

    def test_source_inside_job_refused(self):
        with self.assertRaisesRegex(ValueError, "outside the job"):
            adapter.prepare(SimpleNamespace(input=str(self.input), pages="1", job=str(ROOT)))

    def test_input_hash_drift_refused(self):
        with tempfile.TemporaryDirectory(prefix="paper-drift-") as directory:
            root = Path(directory)
            source = root / "input.pdf"
            source.write_bytes(self.input.read_bytes())
            job = root / "job"
            job.mkdir()
            manifest = adapter.load_json(self.job / "manifest.json")
            manifest["input"] = str(source)
            adapter.save_json(job / "manifest.json", manifest)
            source.write_bytes(source.read_bytes() + b"\n% changed\n")
            with self.assertRaisesRegex(ValueError, "changed since prepare"):
                adapter.load_job(job)

    def test_scanned_and_password_protected_pdfs(self):
        with tempfile.TemporaryDirectory(prefix="paper-special-") as directory:
            root = Path(directory)
            with pymupdf.open(self.input) as source:
                scan = pymupdf.open()
                page = scan.new_page(width=595, height=842)
                page.insert_image(page.rect, pixmap=source[0].get_pixmap())
                scan.save(root / "scan.pdf")
                scan.close()
                source.save(root / "locked.pdf", encryption=pymupdf.PDF_ENCRYPT_AES_256,
                            user_pw="test-only-password", owner_pw="test-only-owner")
            self.assertEqual(adapter.inspect_pdf(root / "scan.pdf")["text_review_pages"], [1])
            with self.assertRaisesRegex(ValueError, "insufficient text"):
                adapter.prepare(SimpleNamespace(input=str(root / "scan.pdf"), pages=None,
                                                job=str(root / "scan-job")))
            with self.assertRaisesRegex(ValueError, "opening password"):
                adapter.inspect_pdf(root / "locked.pdf")

    def test_selected_second_page_real_engine_roundtrip(self):
        # This is a real second BabelDOC run, not a mocked layout or renderer.
        job = ROOT / "page2-job"
        with contextlib.redirect_stdout(io.StringIO()):
            adapter.prepare(SimpleNamespace(input=str(self.input), pages="2", job=str(job)))
            requests = adapter.load_json(job / "segments.json")
            by_id = {item["id"]: item for item in self.translations["segments"]}
            selected = {"schema_version": 1, "segments": [by_id[item["id"]] for item in requests["segments"]]}
            adapter.save_json(job / "translations.json", selected)
            adapter.render(SimpleNamespace(job=str(job), translations=str(job / "translations.json")))
            previews_dir = job / "previews"
            if previews_dir.exists():
                for stale in previews_dir.glob("bilingual-*.png"):
                    stale.unlink()
            adapter.verify(SimpleNamespace(job=str(job), scale=1.5))
        result = adapter.load_json(job / "result.json")
        self.assertNotIn("dual_pdf_path", result)
        self.assertFalse((Path(result["mono_pdf_path"]).parent / "bilingual.en-zh.pdf").exists())
        self.assertFalse(list((job / "previews").glob("bilingual-*.png")))
        with pymupdf.open(result["mono_pdf_path"]) as document:
            self.assertEqual(document.page_count, 1)
            self.assertIn("第二页对照标记", document[0].get_text())
            self.assertEqual(tuple(document[0].rect), (0, 0, 595, 842))
        # Resume must preserve reviewed translations stored in segments.json.
        requests["segments"][0].update(by_id[requests["segments"][0]["id"]])
        adapter.save_json(job / "segments.json", requests)
        with contextlib.redirect_stdout(io.StringIO()):
            adapter.prepare(SimpleNamespace(input=str(self.input), pages="2", job=str(job)))
        resumed = adapter.load_json(job / "segments.json")
        self.assertEqual(resumed["segments"][0]["translation"], requests["segments"][0]["translation"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture", required=True, help="Directory containing demo.pdf and demo-job")
    args, rest = parser.parse_known_args()
    ROOT = Path(args.fixture).resolve(strict=True)
    unittest.main(argv=[__file__, *rest], verbosity=2)
