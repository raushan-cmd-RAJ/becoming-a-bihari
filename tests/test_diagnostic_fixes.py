"""Tests verifying P0/P1/P2 diagnostic fixes across privacy, retrieval, telemetry, and tone."""

import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from bihari.config import DEFAULTS
from bihari.inference import Vibe, VibeResult, classify_by_rules
from bihari.logger import VibeLogger
from bihari.memes import INCOMPATIBLE_BORROWING, MemeRetriever
from bihari.ocr import ScreenTextExtractor
from bihari.packs import LoadedPack
from bihari.privacy import PrivacyFilter
from bihari.spy import DwellTracker, KeyboardTracker, TelemetryEvent


class TestDiagnosticFixes(unittest.TestCase):
    def test_privacy_defaults_and_offline_fetch(self):
        self.assertFalse(DEFAULTS["fetcher"]["online_fetch"])
        self.assertEqual(DEFAULTS["general"]["max_seen_history_files"], 0)
        for kw in ("inbox", "confidential", "dm", "messages", "incognito", "medical", "therapy"):
            self.assertIn(kw, DEFAULTS["privacy"]["blocked_title_keywords"])

    def test_vibe_logger_redacts_title_and_preserves_file_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "vibe_history.db"
            logger_inst = VibeLogger(db)
            logger_inst.record_seen_meme("abc123", file_hash="deadbeef1234", filename="reddit_test_abc123.png")
            logger_inst.log(
                app_name="chrome.exe",
                window_title="Confidential Payroll Sheet - Google Chrome",
                result=VibeResult(Vibe.FLOW_STATE, 0.85, "rules"),
                trigger="window_change",
                meme_shown="reddit_test_abc123.png",
            )
            logger_inst.close()

            conn = sqlite3.connect(str(db))
            title_row = conn.execute("SELECT window_title FROM vibe_log").fetchone()
            hash_row = conn.execute("SELECT file_hash FROM seen_memes WHERE meme_id='abc123'").fetchone()
            conn.close()

            self.assertIsNotNone(title_row)
            self.assertNotIn("Payroll", title_row[0])
            self.assertTrue(title_row[0].startswith("title_sha256:"))
            self.assertEqual(hash_row[0], "deadbeef1234")

    def test_ocr_respects_privacy_filter_and_scans_new_hwnd(self):
        pf = PrivacyFilter(blocked_apps=["keepassxc.exe"], blocked_keywords=["inbox", "confidential"])
        extractor = ScreenTextExtractor(privacy_filter=pf)
        extractor._available = True
        extractor._last_hwnd = 100
        extractor._last_scan_time = time.monotonic()
        extractor._last_extracted_text = "cached text"

        # Sensitive window suppressed before capture
        self.assertIsNone(extractor.extract_text(100, "chrome.exe", window_title="My Confidential Inbox"))

        # Same hwnd within cooldown returns cached text
        self.assertEqual(extractor.extract_text(100, "chrome.exe", min_interval_seconds=5.0, window_title="Feed"), "cached text")

        # Different hwnd bypasses old hwnd cooldown and attempts capture
        with patch("bihari.ocr.capture_active_window_bitmap", return_value=None) as mock_cap:
            extractor.extract_text(200, "chrome.exe", min_interval_seconds=5.0, window_title="Feed")
            mock_cap.assert_called_once()

    def test_dwell_tracker_normalizes_dirty_buffers(self):
        dt = DwellTracker(preserve_on_switch=False, normalize_titles=True)
        t0 = 1000.0
        dt.switch_window("code.exe", "● main.py - Visual Studio Code", now=t0)
        dwell = dt.switch_window("code.exe", "main.py - Visual Studio Code", now=t0 + 600.0)
        self.assertGreaterEqual(dwell, 10.0)

    def test_mouse_activity_prevents_false_stillness(self):
        kt = KeyboardTracker()
        kt.on_mouse_activity(100, 200)
        self.assertTrue(kt.is_user_active(30.0))
        event = TelemetryEvent(
            app_name="chrome.exe",
            window_title="Python Documentation - Read the Docs",
            typing_speed=0,
            backspace_rate=0.0,
            backspace_count=0,
            window_switches_3min=0,
            dwell_minutes=5.0,
            is_user_active=True,
        )
        res = classify_by_rules(event)
        self.assertIsNotNone(res)
        self.assertNotEqual(res.vibe, Vibe.STILLNESS)

    def test_retriever_gate1_gate2_tone_filter_and_non_destructive_prune(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            meme_dir = root / "memes"
            db = root / "vibe_history.db"
            pack_root = root / "pack"
            img_dir = pack_root / "memes" / "fighting_the_code"
            img_dir.mkdir(parents=True, exist_ok=True)
            bad_img = img_dir / "bad.png"
            good_img = img_dir / "good.png"
            bad_img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 100)
            good_img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"1" * 100)

            manifest = {
                "vibes": {
                    "SYNTAX_RAGE": {
                        "folder": "memes/fighting_the_code",
                        "assets": [
                            {
                                "filename": "bad.png",
                                "tone_scores": {"neutrality": 0.2, "judgment_risk": 0.9, "entertainment_noise": 0.8},
                            },
                            {
                                "filename": "good.png",
                                "mirror_description": "quietly staring at a compiler error",
                                "vad": {"valence": -0.7, "arousal": 0.85, "dominance": -0.55},
                                "tone_scores": {"neutrality": 0.95, "judgment_risk": 0.0, "entertainment_noise": 0.0},
                            },
                        ],
                    }
                }
            }

            pack = LoadedPack(
                pack_id="test-pack",
                name="Test Pack",
                version="1.0.0",
                brand_track="vihara",
                author={"name": "Test"},
                description="Test",
                root_path=pack_root,
                manifest=manifest,
            )

            class FakePackMgr:
                def get_active_pack(self):
                    return pack
                def get_pack(self, pid):
                    return pack

            retriever = MemeRetriever(
                meme_dir=meme_dir,
                cooldown_seconds=0,
                history_db=db,
                pack_manager=FakePackMgr(),
                max_seen_history_files=0,
                fit_threshold=0.20,
            )

            # Gate 1 abstains on low confidence
            self.assertIsNone(retriever.get_meme(Vibe.SYNTAX_RAGE, time.time(), confidence=0.30))

            # Tone filter rejects bad.png and picks good.png
            chosen = retriever.get_meme(Vibe.SYNTAX_RAGE, time.time(), confidence=0.90)
            self.assertEqual(chosen, good_img)

            # Non-destructive prune preserves files
            self.assertEqual(retriever.prune_seen_memes(0), 0)
            self.assertTrue(good_img.exists())

            # Symmetric borrowing exclusion
            self.assertIn(Vibe.STILLNESS, INCOMPATIBLE_BORROWING[Vibe.SYNTAX_RAGE])
            self.assertIn(Vibe.FLOW_STATE, INCOMPATIBLE_BORROWING[Vibe.SYNTAX_RAGE])

            # Implicit feedback updates bandit weight
            retriever.record_feedback(good_img, -1.0)
            self.assertLess(retriever._bandit_weights.get("good", 0.0), 0.0)

    def test_user_config_save_and_override_roundtrip(self):
        import os
        from bihari.config import get_user_config_path, load_config, save_user_config
        from bihari.tray import SystemTray

        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {"LOCALAPPDATA": tmp}):
                user_path = get_user_config_path()
                self.assertEqual(user_path, Path(tmp) / "Vihara" / "config.toml")

                cfg = load_config()
                cfg["fetcher"]["online_fetch"] = True
                cfg["general"]["meme_cooldown_seconds"] = 180
                save_user_config(cfg)

                reloaded = load_config()
                self.assertTrue(reloaded["fetcher"]["online_fetch"])
                self.assertEqual(reloaded["general"]["meme_cooldown_seconds"], 180)

        tray = SystemTray(
            on_pause=lambda: None,
            on_resume=lambda: None,
            on_quit=lambda: None,
            on_open_memes=lambda: None,
            online_fetch_enabled=False,
        )
        self.assertFalse(tray.online_fetch_enabled)
        tray.set_online_fetch(True)
        self.assertTrue(tray.online_fetch_enabled)

    def test_bundled_default_pack_is_curated_and_situational(self):
        from bihari.context import WindowContext
        from bihari.packs import PackManager

        repo_pack = Path(__file__).resolve().parent.parent / "packs" / "default.lucidpack"
        self.assertTrue(repo_pack.is_file())

        with tempfile.TemporaryDirectory() as tmp:
            pm = PackManager(
                packs_dir=Path(tmp) / "packs",
                bundled_pack_path=repo_pack,
                auto_start_watcher=False,
            )
            pack = pm.get_active_pack()
            self.assertIsNotNone(pack)
            self.assertEqual(pack.version, "1.0.0")

            for vibe in Vibe:
                memes = pack.get_memes(vibe)
                meta = pack.get_asset_metadata(vibe)
                self.assertGreaterEqual(len(memes), 1, f"Missing curated meme for {vibe.value}")
                for m in memes:
                    item = meta.get(m.name.lower())
                    self.assertIsNotNone(item, f"Missing metadata for {m.name}")
                    self.assertIn("vad", item)
                    self.assertIn("mirror_description", item)
                    self.assertLessEqual(item["tone_scores"]["judgment_risk"], 0.1)

            retriever = MemeRetriever(
                meme_dir=Path(tmp) / "memes",
                cooldown_seconds=0,
                history_db=Path(tmp) / "vibe_history.db",
                pack_manager=pm,
            )
            docs_ctx = WindowContext(subject="Reading Research Docs", category="reading", is_specific=True)
            picked = retriever.get_meme(Vibe.FLOW_STATE, time.time(), context=docs_ctx, confidence=0.90)
            self.assertIsNotNone(picked)
            self.assertEqual(picked.name, "flow_quiet_desk_lamp.png")


if __name__ == "__main__":
    unittest.main()
