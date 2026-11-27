"""Two-pass BabelDOC adapter. No translation API, credential discovery or network proxy.

The agent translates exported segments; BabelDOC alone parses and typesets the PDF.
BabelDOC may download its public layout/font assets on first use.
"""
from __future__ import annotations

import argparse
from collections import Counter
from importlib.metadata import PackageNotFoundError, version
import hashlib
import json
import logging
from pathlib import Path
import re
import shutil
import sys
import threading
import uuid

ENGINE_VERSION = "0.7.1"
SCHEMA = 1
PLACEHOLDERS = re.compile(r"\{v\d+\}|</?style\b[^>]*>|\{\{\d+\}\}")


def emit(value):
    print(json.dumps(value, ensure_ascii=False, indent=2))


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def save_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def file_hash(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def segment_id(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def engine_check():
    try:
        actual = version("BabelDOC")
    except PackageNotFoundError:
        raise ValueError("BabelDOC is not installed. Run scripts/setup.ps1 first.")
    if actual != ENGINE_VERSION:
        raise ValueError(f"Expected BabelDOC {ENGINE_VERSION}, found {actual}. Run setup.ps1.")
    return actual


def select_pages(spec, count):
    if not spec:
        return list(range(1, count + 1))
    pages = set()
    for part in spec.split(","):
        part = part.strip()
        if re.fullmatch(r"\d+", part):
            start = end = int(part)
        elif re.fullmatch(r"\d+-\d+", part):
            start, end = map(int, part.split("-"))
        else:
            raise ValueError("Pages must look like 1-2,4,6-8; numbers start at 1.")
        if not 1 <= start <= end <= count:
            raise ValueError(f"Page range {part} is outside 1..{count} or reversed.")
        pages.update(range(start, end + 1))
    if not pages:
        raise ValueError("No pages selected.")
    return sorted(pages)


def inspect_pdf(path, pages=None):
    import pymupdf
    path = Path(path).resolve(strict=True)
    with pymupdf.open(path) as doc:
        if doc.needs_pass:
            raise ValueError("The PDF requires an opening password; provide a decrypted copy.")
        selected = select_pages(pages, doc.page_count)
        data = []
        for number in selected:
            page = doc[number - 1]
            text = page.get_text()
            count = len(re.sub(r"\s", "", text))
            data.append({"page": number, "width": page.rect.width,
                         "height": page.rect.height, "text_characters": count,
                         "image_count": len(page.get_images()),
                         "needs_text_review": count < 20})
        return {"input": str(path), "sha256": file_hash(path),
                "page_count": doc.page_count, "selected_pages": selected,
                "pages": data, "text_review_pages": [p["page"] for p in data if p["needs_text_review"]]}


def validate_translations(segments, document):
    entries = document.get("segments") if isinstance(document, dict) else None
    if not isinstance(entries, list):
        raise ValueError("Translations must be an object containing a segments array.")
    expected = {x["id"]: x["source"] for x in segments}
    result = {}
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("id") not in expected:
            raise ValueError("Unknown translation id or invalid segment entry.")
        key = entry["id"]
        if key in result:
            raise ValueError(f"Duplicate translation id: {key}")
        if "source" in entry and entry["source"] != expected[key]:
            raise ValueError(f"Source text changed for {key}.")
        translated = entry.get("translation")
        if not isinstance(translated, str) or not translated.strip():
            raise ValueError(f"Missing translation for {key}.")
        if Counter(PLACEHOLDERS.findall(expected[key])) != Counter(PLACEHOLDERS.findall(translated)):
            raise ValueError(f"Formula/style placeholder mismatch for {key}.")
        keep_original = entry.get("keep_original", False) is True
        if re.sub(r"\s+", "", translated) == re.sub(r"\s+", "", expected[key]) and not keep_original:
            raise ValueError(f"Unchanged source for {key}; set keep_original=true only for intentional proper names/codes.")
        if len(re.findall(r"[A-Za-z]{2,}", expected[key])) >= 6 and not keep_original and not re.search(r"[\u3400-\u9fff]", translated):
            raise ValueError(f"English paragraph {key} has no Chinese translation; review it explicitly.")
        result[key] = translated
    if set(result) != set(expected):
        raise ValueError(f"Missing {len(set(expected) - set(result))} translations.")
    return result


def make_translator(mode, values=None):
    from babeldoc.translator.translator import BaseTranslator
    from babeldoc.translator.translator import set_translate_rate_limiter
    set_translate_rate_limiter(10000)

    class FileTranslator(BaseTranslator):
        name = "agent_file_v1"
        model = "current-chat-agent"

        def __init__(self):
            super().__init__("en", "zh", ignore_cache=True)
            self.seen = {}
            self.missing = {}
            self.lock = threading.Lock()

        def do_llm_translate(self, text, rate_limit_params=None):
            # This exact exception tells BabelDOC to use its ordinary paragraph path.
            raise NotImplementedError

        def do_translate(self, text, rate_limit_params=None):
            key = segment_id(text)
            with self.lock:
                self.seen[key] = text
                if mode == "collect":
                    return text
                if key not in values:
                    self.missing[key] = text
                    # BabelDOC can swallow callback errors. Record and fail again after it returns.
                    raise ValueError(f"Untranslated segment: {key}")
                return values[key]

        def get_formular_placeholder(self, placeholder_id):
            return ("{v" + str(placeholder_id) + "}",
                    r"\{\s*v\s*" + re.escape(str(placeholder_id)) + r"\s*\}")

        def get_rich_text_left_placeholder(self, placeholder_id):
            return (f'<style id="{placeholder_id}">',
                    r'<style\s+id="' + re.escape(str(placeholder_id)) + r'">')

        def get_rich_text_right_placeholder(self, placeholder_id):
            return ("</style>", r"</style>")

    return FileTranslator()


def run_engine(manifest, translator, out_dir, work_dir):
    from babeldoc.format.pdf.high_level import init, translate
    from babeldoc.format.pdf.translation_config import TranslationConfig
    init()
    # Direct API use is pinned: BabelDOC declares these interfaces internal.
    config = TranslationConfig(
        translator=translator, input_file=manifest["input"], lang_in="en", lang_out="zh",
        doc_layout_model=None, pages=",".join(map(str, manifest["selected_pages"])),
        output_dir=str(out_dir), working_dir=str(work_dir),
        debug=False, use_rich_pbar=False, qps=1, pool_max_workers=1,
        auto_extract_glossary=False, save_auto_extracted_glossary=False,
        disable_same_text_fallback=True, disable_rich_text_translate=True,
        only_include_translated_page=True, use_alternating_pages_dual=False,
        min_text_length=1,
    )
    return translate(config)


def load_job(job):
    job = Path(job).resolve(strict=True)
    manifest = load_json(job / "manifest.json")
    if manifest.get("schema_version") != SCHEMA or manifest.get("engine_version") != ENGINE_VERSION:
        raise ValueError("Job schema or engine version does not match this adapter.")
    if Path(manifest["input"]).resolve().is_relative_to(job):
        raise ValueError("Input PDF must be outside the job directory to protect the original.")
    if file_hash(manifest["input"]) != manifest["sha256"]:
        raise ValueError("Input PDF changed since prepare; create a new job directory.")
    return job, manifest


def prepare(args):
    engine_check()
    info = inspect_pdf(args.input, args.pages)
    if info["text_review_pages"]:
        raise ValueError(f"Pages {info['text_review_pages']} have insufficient text. Review or OCR them first.")
    job = Path(args.job).resolve()
    if Path(info["input"]).is_relative_to(job):
        raise ValueError("Input PDF must be outside the job directory to protect the original.")
    manifest = {"schema_version": SCHEMA, "engine_version": ENGINE_VERSION,
                "input": info["input"], "sha256": info["sha256"],
                "selected_pages": info["selected_pages"], "source_language": "en",
                "target_language": "zh", "inspection": info,
                "adapter": "paragraph-file-v1"}
    if (job / "manifest.json").exists() and load_json(job / "manifest.json") != manifest:
        raise ValueError("This job directory belongs to a different input or page range. Use a new directory.")
    job.mkdir(parents=True, exist_ok=True)
    save_json(job / "manifest.json", manifest)
    translator = make_translator("collect")
    result = run_engine(manifest, translator, job / "collection-not-a-translation", job / "prepare-work")
    previous = {}
    if (job / "segments.json").exists():
        previous = {item["id"]: item for item in load_json(job / "segments.json")["segments"]}
    segments = []
    for key, value in sorted(translator.seen.items()):
        prior = previous.get(key, {})
        item = {"id": key, "source": value, "translation": ""}
        if prior.get("source") == value:
            item["translation"] = prior.get("translation", "")
            if prior.get("keep_original") is True:
                item["keep_original"] = True
        segments.append(item)
    if not segments:
        raise ValueError("No translatable segments were collected. Inspect the PDF and layout output.")
    save_json(job / "segments.json", {"schema_version": SCHEMA, "segments": segments})
    emit({"status": "awaiting_agent_translation", "segments": len(segments),
          "segments_file": str(job / "segments.json"), "job": str(job)})


def render(args):
    engine_check()
    job, manifest = load_job(args.job)
    segments = load_json(job / "segments.json")["segments"]
    for item in segments:
        if item["id"] != segment_id(item["source"]):
            raise ValueError("A segment id does not match its source text.")
    values = validate_translations(segments, load_json(args.translations))
    translator = make_translator("render", values)
    stage = job / "render-staging"
    result = run_engine(manifest, translator, stage, job / "render-work")
    if translator.missing:
        save_json(job / "new-segments.json", {"schema_version": SCHEMA, "segments": [
            {"id": k, "source": v, "translation": ""} for k, v in translator.missing.items()]})
        raise ValueError("BabelDOC requested new segments; no final output published. Read new-segments.json and re-prepare consistently.")
    if set(translator.seen) != set(values):
        raise ValueError("The set of segments changed between passes; no final output published.")
    run_id = uuid.uuid4().hex[:12]
    pending = job / "output" / (".pending-" + run_id)
    output = job / "output" / run_id
    pending.mkdir(parents=True, exist_ok=False)
    files = {}
    for attr, name in (("mono_pdf_path", "translated.zh.pdf"), ("dual_pdf_path", "bilingual.en-zh.pdf")):
        path = getattr(result, attr, None)
        if not path or not Path(path).is_file():
            raise ValueError(f"Engine did not produce {attr}.")
        shutil.copyfile(path, pending / name)
        files[attr] = str(output / name)
    # Both PDFs become visible together under a fresh immutable directory.
    pending.rename(output)
    summary = {"status": "rendered_requires_visual_review", "engine_version": ENGINE_VERSION,
               "input_sha256": manifest["sha256"], "translation_sha256": file_hash(args.translations),
               "segments_translated": len(values), "missing_segments": 0,
               "selected_pages": manifest["selected_pages"], **files}
    save_json(job / "result.json", summary)
    emit(summary)


def verify(args):
    import pymupdf
    job, manifest = load_job(args.job)
    result = load_json(job / "result.json")
    previews = job / "previews"
    previews.mkdir(exist_ok=True)
    issues = []
    reports = []
    with pymupdf.open(manifest["input"]) as source, pymupdf.open(result["mono_pdf_path"]) as output:
        if output.page_count != len(manifest["selected_pages"]):
            issues.append("Monolingual output page count differs from selected pages.")
        for index, page in enumerate(output):
            original_number = manifest["selected_pages"][index] if index < len(manifest["selected_pages"]) else None
            text = page.get_text()
            cjk_count = len(re.findall(r"[\u3400-\u9fff]", text))
            outside = 0
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    for span in line["spans"]:
                        box = pymupdf.Rect(span["bbox"])
                        if not (page.rect + (-1, -1, 1, 1)).contains(box):
                            outside += 1
            if original_number:
                before = source[original_number - 1]
                if abs(before.rect.width - page.rect.width) > .1 or abs(before.rect.height - page.rect.height) > .1:
                    issues.append(f"Page {original_number}: page dimensions changed.")
                before.get_pixmap(matrix=pymupdf.Matrix(args.scale, args.scale), alpha=False).save(previews / f"source-{original_number:04}.png")
            if not text.strip():
                issues.append(f"Page {original_number}: blank searchable text layer.")
            if outside:
                issues.append(f"Page {original_number}: {outside} text spans outside page boundaries.")
            image = previews / f"translated-{index + 1:04}.png"
            page.get_pixmap(matrix=pymupdf.Matrix(args.scale, args.scale), alpha=False).save(image)
            reports.append({"output_page": index + 1, "source_page": original_number,
                            "cjk_characters": cjk_count, "text_characters": len(text),
                            "outside_page_spans": outside, "preview": str(image)})
    if not any(p["cjk_characters"] for p in reports):
        issues.append("No Chinese characters were found in the output text layer.")
    with pymupdf.open(result["dual_pdf_path"]) as dual:
        if dual.page_count != len(manifest["selected_pages"]):
            issues.append("Side-by-side bilingual output page count differs from selected pages.")
        for index, page in enumerate(dual):
            page.get_pixmap(matrix=pymupdf.Matrix(args.scale, args.scale), alpha=False).save(previews / f"bilingual-{index + 1:04}.png")
    report = {"automated_checks_passed": not issues, "issues": issues, "pages": reports,
              "visual_review": "pending; inspect source, translated and bilingual previews with an image tool",
              "limits": ["No automatic claim of formula, figure, table or semantic equivalence.",
                         "Image-internal English may remain; this adapter does not perform OCR."]}
    save_json(job / "qa.json", report)
    emit(report)
    if issues:
        raise ValueError("Automatic checks failed; review qa.json.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor")
    p = sub.add_parser("inspect")
    p.add_argument("input")
    p.add_argument("--pages")
    p = sub.add_parser("prepare")
    p.add_argument("input")
    p.add_argument("--job", required=True)
    p.add_argument("--pages")
    p = sub.add_parser("render")
    p.add_argument("--job", required=True)
    p.add_argument("--translations", required=True)
    p = sub.add_parser("verify")
    p.add_argument("--job", required=True)
    p.add_argument("--scale", type=float, default=1.5)
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if args.command == "doctor":
        emit({"engine_version": engine_check(), "python": sys.version,
              "python_executable": sys.executable, "translation_mode": "current-agent-file-replay",
              "extra_translation_api_key_required": False})
    elif args.command == "inspect":
        emit(inspect_pdf(args.input, args.pages))
    elif args.command == "prepare":
        prepare(args)
    elif args.command == "render":
        render(args)
    else:
        if not 0 < args.scale <= 4:
            raise ValueError("Preview scale must be >0 and <=4.")
        verify(args)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(json.dumps({"status": "error", "error": str(error)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
