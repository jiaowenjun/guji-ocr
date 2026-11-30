"""Relocation must keep active registrations and frozen font sources readable."""
import json
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import paths
from fonts.font_history import committed_annotation


class RepositoryLayoutTests(unittest.TestCase):
    def test_annotation_provenance_reads_head_before_and_after_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def git(*args):
                subprocess.run(["git", "-c", "user.name=Layout Test", "-c",
                                "user.email=layout@example.invalid", *args],
                               cwd=root, check=True, capture_output=True)
            git("init")
            old = root / "kangxi-gold/annotations/0733.gj"
            old.parent.mkdir(parents=True)
            old.write_text("@733\n旧提交\n")
            git("add", ".")
            git("commit", "-m", "old layout")
            self.assertEqual(committed_annotation(733, root), "@733\n旧提交\n")
            new = root / "datasets/kangxi-gold/annotations/0733.gj"
            new.parent.mkdir(parents=True)
            old.rename(new)
            new.write_text("@733\n新提交\n")
            git("add", "-A")
            git("commit", "-m", "new layout")
            new.write_text("未提交的编辑，不应作为历史依据\n")
            self.assertEqual(committed_annotation(733, root), "@733\n新提交\n")

    def test_application_and_dataset_entrypoints_exist(self):
        for path in (
            paths.PREVIEW_DIR / "package.json",
            paths.IDS_DIR / "web/package.json",
            paths.PADDLEOCR_DIR / "paddleocr_baseline/__main__.py",
            paths.GOLD_DIR / "manifest.json",
        ):
            with self.subTest(path=path):
                self.assertTrue(path.is_file())

    def test_current_font_registration_resolves(self):
        registry = json.loads((paths.PREVIEW_DIR / "src/pua-registry.json").read_text())
        for entry in registry["glyphs"]:
            for record in (entry, *entry.get("font_overrides", {}).values()):
                for value in [record[k] for k in ("source", "verify_image") if k in record] + record.get("fonts", []):
                    with self.subTest(cp=entry["cp"], path=value):
                        self.assertTrue(paths.repo_path(value).is_file())

    def test_frozen_recipes_resolve_legacy_sources_without_rewriting(self):
        recipes = list(paths.FONT_SOURCES_DIR.glob("*-songti-v*.json"))
        self.assertTrue(recipes)
        for file in recipes:
            recipe = json.loads(file.read_text())
            references = [d["font"] for d in recipe.get("external_donors", [])]
            if recipe.get("scan_source"):
                references.append(recipe["scan_source"])
            for value in references:
                with self.subTest(recipe=file.name, path=value):
                    self.assertTrue(paths.repo_path(value).is_file())

    def test_absolute_legacy_paths_and_external_paths(self):
        self.assertEqual(
            paths.repo_path(paths.REPO_ROOT / "guji-preview-grid/public/fonts"),
            paths.PREVIEW_DIR / "public/fonts",
        )
        with tempfile.TemporaryDirectory() as tmp:
            external = Path(tmp) / "guji-preview-grid/custom.ttf"
            self.assertEqual(paths.repo_path(external), external)
            self.assertEqual(paths.repo_path("kangxi-gold/manifest.json", Path(tmp)),
                             Path(tmp) / "datasets/kangxi-gold/manifest.json")
