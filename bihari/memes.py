"""
Module 3: THE MEME RETRIEVER — Local meme selector.

Maintains a local directory tree with subfolders for each vibe tag.
When a vibe is classified with sufficient confidence, selects a random
meme image from the corresponding folder, with deduplication to avoid
showing the same meme twice in a row.
"""

import random
import collections
import logging
import hashlib
import math
import re
import time
from pathlib import Path
from typing import Any, Callable, Optional, Union

from .inference import Vibe, VIBE_FOLDER_NAMES
from .logger import extract_canonical_id


def compute_file_hash(path: Union[str, Path]) -> str:
    """Compute SHA-256 hash of image contents for duplicate detection."""
    p = Path(path)
    if not p.is_file():
        return ""
    try:
        h = hashlib.sha256()
        with open(p, "rb") as f:
            while chunk := f.read(65536):
                h.update(chunk)
        return h.hexdigest().lower()
    except Exception:
        return ""


# ── Semantic Vibe Affinity Clusters (Prioritized Borrowing) ──
VIBE_AFFINITY_CLUSTERS: dict[Vibe, list[Vibe]] = {
    # Distraction & Browsing
    Vibe.LOST_IN_SCROLL: [Vibe.WANDERING, Vibe.TAB_BUTTERFLY, Vibe.AFTERNOON_DRIFT, Vibe.STILLNESS],
    Vibe.WANDERING: [Vibe.LOST_IN_SCROLL, Vibe.TAB_BUTTERFLY, Vibe.AFTERNOON_DRIFT, Vibe.STILLNESS],
    Vibe.TAB_BUTTERFLY: [Vibe.LOST_IN_SCROLL, Vibe.WANDERING, Vibe.AFTERNOON_DRIFT, Vibe.STILLNESS],
    Vibe.AFTERNOON_DRIFT: [Vibe.WANDERING, Vibe.LOST_IN_SCROLL, Vibe.STILLNESS, Vibe.MEETING_RECOVERY],
    Vibe.STILLNESS: [Vibe.AFTERNOON_DRIFT, Vibe.WANDERING, Vibe.MEETING_RECOVERY],

    # Work Strain & Exhaustion
    Vibe.BURNOUT_APPROACHING: [Vibe.MEETING_RECOVERY, Vibe.MOUNTING_FRICTION, Vibe.AFTERNOON_DRIFT],
    Vibe.MEETING_RECOVERY: [Vibe.BURNOUT_APPROACHING, Vibe.AFTERNOON_DRIFT, Vibe.STILLNESS],

    # Technical & Problem Solving
    Vibe.SYNTAX_RAGE: [Vibe.HELP_SEEKING, Vibe.MOUNTING_FRICTION, Vibe.GRINDING],
    Vibe.HELP_SEEKING: [Vibe.SYNTAX_RAGE, Vibe.MOUNTING_FRICTION, Vibe.GRINDING],
    Vibe.MOUNTING_FRICTION: [Vibe.SYNTAX_RAGE, Vibe.HELP_SEEKING, Vibe.BURNOUT_APPROACHING],

    # Productive Flow
    Vibe.FLOW_STATE: [Vibe.GRINDING, Vibe.STILLNESS],
    Vibe.GRINDING: [Vibe.FLOW_STATE, Vibe.MOUNTING_FRICTION],
}

# ── Continuous VAD (Valence, Arousal, Dominance ∈ [-1, 1]^3) Anchors per Vibe ──
VIBE_VAD_ANCHORS: dict[Vibe, tuple[float, float, float]] = {
    Vibe.FLOW_STATE: (0.65, 0.35, 0.70),
    Vibe.GRINDING: (0.10, 0.45, 0.40),
    Vibe.BURNOUT_APPROACHING: (-0.55, -0.35, -0.60),
    Vibe.SYNTAX_RAGE: (-0.70, 0.85, -0.55),
    Vibe.HELP_SEEKING: (-0.25, 0.40, -0.25),
    Vibe.MOUNTING_FRICTION: (-0.45, 0.60, -0.40),
    Vibe.WANDERING: (0.05, -0.20, 0.10),
    Vibe.LOST_IN_SCROLL: (-0.15, -0.45, -0.45),
    Vibe.TAB_BUTTERFLY: (-0.20, 0.45, -0.30),
    Vibe.STILLNESS: (0.25, -0.70, 0.25),
    Vibe.MEETING_RECOVERY: (-0.30, -0.50, -0.20),
    Vibe.AFTERNOON_DRIFT: (-0.10, -0.60, -0.15),
}

# ── Strictly Incompatible Borrowing Pairs (Symmetric) ──
# Leisure, resting, and browsing must NEVER borrow technical syntax rage / help seeking,
# and acute technical friction must NEVER borrow stillness, flow, or leisure states.
INCOMPATIBLE_BORROWING: dict[Vibe, set[Vibe]] = {
    Vibe.LOST_IN_SCROLL: {Vibe.SYNTAX_RAGE, Vibe.HELP_SEEKING, Vibe.FLOW_STATE},
    Vibe.TAB_BUTTERFLY: {Vibe.SYNTAX_RAGE, Vibe.HELP_SEEKING, Vibe.FLOW_STATE},
    Vibe.WANDERING: {Vibe.SYNTAX_RAGE, Vibe.HELP_SEEKING, Vibe.FLOW_STATE},
    Vibe.STILLNESS: {Vibe.SYNTAX_RAGE, Vibe.HELP_SEEKING, Vibe.MOUNTING_FRICTION},
    Vibe.AFTERNOON_DRIFT: {Vibe.SYNTAX_RAGE, Vibe.HELP_SEEKING, Vibe.FLOW_STATE},
    Vibe.BURNOUT_APPROACHING: {Vibe.SYNTAX_RAGE, Vibe.FLOW_STATE},
    Vibe.MEETING_RECOVERY: {Vibe.SYNTAX_RAGE, Vibe.FLOW_STATE},
    Vibe.SYNTAX_RAGE: {Vibe.STILLNESS, Vibe.FLOW_STATE, Vibe.LOST_IN_SCROLL, Vibe.TAB_BUTTERFLY, Vibe.WANDERING, Vibe.AFTERNOON_DRIFT, Vibe.MEETING_RECOVERY},
    Vibe.HELP_SEEKING: {Vibe.STILLNESS, Vibe.FLOW_STATE, Vibe.LOST_IN_SCROLL, Vibe.TAB_BUTTERFLY, Vibe.WANDERING, Vibe.AFTERNOON_DRIFT, Vibe.MEETING_RECOVERY},
    Vibe.FLOW_STATE: {Vibe.SYNTAX_RAGE, Vibe.LOST_IN_SCROLL, Vibe.TAB_BUTTERFLY, Vibe.WANDERING, Vibe.BURNOUT_APPROACHING, Vibe.MEETING_RECOVERY, Vibe.AFTERNOON_DRIFT},
}


MEME_README_TEXT = (
    "=== Vihara — Visual Mirror Library ===\n"
    "\n"
    "Drop your visual reflection images (.jpg, .png, .gif, .webp) into the\n"
    "matching subfolder:\n"
    "\n"
    "  Intensity:\n"
    "    in-the-zone/          — steady, absorbed focus\n"
    "    the-long-grind/       — sustained effort over time\n"
    "    running-on-fumes/     — low energy after extended output\n"
    "\n"
    "  Friction:\n"
    "    fighting-the-code/    — repeated edits and high error friction\n"
    "    asking-the-internet/  — searching for answers\n"
    "    mounting-friction/    — rising resistance\n"
    "\n"
    "  Scatter:\n"
    "    just-wandering/       — unanchored attention\n"
    "    lost-in-the-scroll/   — passive feed absorption\n"
    "    tab-butterfly/        — rapid context switching\n"
    "\n"
    "  Downtime:\n"
    "    the-great-pause/      — quiet stillness\n"
    "    post-meeting-recovery/ — decompressing after a call\n"
    "    afternoon-drift/      — low-energy midday drift\n"
    "\n"
    "The tool shows a meme as a neutral mirror of your present\n"
    "state — no judgment, no entertainment.\n"
)

logger = logging.getLogger(__name__)


class MemeRetriever:
    """
    Selects memes from a local folder structure.

    Directory layout:
      <meme_dir>/
        in-the-zone/       *.jpg, *.png, *.gif, *.webp
        fighting-the-code/ ...
        just-wandering/    ...
        lost-in-the-scroll/...
        the-great-pause/   ...
    """

    VALID_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".gif", ".webp"})

    def __init__(
        self,
        meme_dir: Path,
        cooldown_seconds: int = 300,
        history_db: Optional[Path] = None,
        pack_manager: Optional[Any] = None,
        never_repeat: bool = False,
        repeat_cooloff_days: float = 0.0,
        max_seen_history_files: int = 0,
        embed_fn: Optional[Callable[[str], Any]] = None,
        fit_threshold: float = 0.22,
    ):
        """
        Args:
            meme_dir: Root directory containing vibe subfolders.
            cooldown_seconds: Minimum seconds between meme displays.
            history_db: Path to vibe_history.db for persistent cross-session deduplication.
            pack_manager: Optional PackManager instance for loaded .lucidpack memes.
            never_repeat: Strict zero-repeat mode — never show a meme twice within cooloff.
            repeat_cooloff_days: Days after which a seen meme can re-enter rotation (0 = permanent).
            max_seen_history_files: Retained for config compatibility (0 = never delete local files).
            embed_fn: Optional callable returning normalized embedding vector for semantic matching.
            fit_threshold: Minimum dual-space score required before abstaining to text-only reflection.
        """
        self.meme_dir = Path(meme_dir)
        self.cooldown = cooldown_seconds
        self.pack_manager = pack_manager
        self.never_repeat = never_repeat
        self.history_db = Path(history_db) if history_db else None
        self.repeat_cooloff_days = repeat_cooloff_days
        self.max_seen_history_files = max_seen_history_files
        self.embed_fn = embed_fn
        self.fit_threshold = fit_threshold

        # Track lifetime seen IDs and content hashes
        self._seen_ids: set[str] = set()
        self._seen_hashes: set[str] = set()
        self._hash_cache: dict[str, str] = {}
        self._recent: collections.deque = collections.deque(maxlen=100)
        self._last_shown_time: float = 0
        self._last_shown_map: dict[str, float] = {}
        self._meta_embed_cache: dict[str, Any] = {}
        self._bandit_weights: dict[str, float] = {}
        self.last_selected_metadata: Optional[dict[str, Any]] = None

        # Load lifetime seen history from SQLite if available
        if self.history_db and self.history_db.exists():
            self._load_seen_history()

        # Ensure folder structure exists on init
        self._ensure_folders()

    def _load_seen_history(self):
        """Load all lifetime seen meme IDs and hashes from SQLite, backfilling hashes from disk."""
        try:
            import sqlite3
            conn = sqlite3.connect(str(self.history_db), timeout=2.0)
            cursor = conn.cursor()
            # Ensure seen_memes table exists
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS seen_memes (
                    meme_id TEXT PRIMARY KEY,
                    file_hash TEXT,
                    filename TEXT,
                    shown_at REAL
                )
            """)
            # Check if seen_memes has data; if empty, migrate from vibe_log
            cursor.execute("SELECT COUNT(*) FROM seen_memes")
            if cursor.fetchone()[0] == 0:
                cursor.execute(
                    "SELECT DISTINCT meme_shown, timestamp FROM vibe_log "
                    "WHERE meme_shown IS NOT NULL AND meme_shown != ''"
                )
                for (m_name, ts) in cursor.fetchall():
                    if m_name:
                        cid = extract_canonical_id(m_name).lower()
                        cursor.execute(
                            "INSERT OR IGNORE INTO seen_memes (meme_id, file_hash, filename, shown_at) "
                            "VALUES (?, ?, ?, ?)",
                            (cid, "", m_name, float(ts) if ts else 0.0),
                        )
                conn.commit()

            # Cool-off period check: purge expired cooloff records so older memes can re-enter rotation
            now = time.time()
            cooloff_threshold = 0.0
            if self.repeat_cooloff_days and self.repeat_cooloff_days > 0:
                cooloff_threshold = now - (self.repeat_cooloff_days * 86400.0)
                cursor.execute(
                    "DELETE FROM seen_memes WHERE shown_at > 0 AND shown_at < ?",
                    (cooloff_threshold,),
                )
                conn.commit()

            cursor.execute("SELECT meme_id, file_hash, filename, shown_at FROM seen_memes")
            rows = cursor.fetchall()

            # Build a local disk file lookup to backfill missing hashes
            disk_files: dict[str, Path] = {}
            if self.meme_dir.exists():
                for f in self.meme_dir.rglob("*"):
                    if f.is_file() and f.suffix.lower() in self.VALID_EXTENSIONS:
                        disk_files[f.name.lower()] = f

            backfilled_updates = []
            for meme_id, f_hash, filename, shown_at in rows:
                s_time = float(shown_at or 0.0)
                if cooloff_threshold > 0 and s_time > 0 and s_time < cooloff_threshold:
                    continue  # Cooloff expired, allow meme to be seen again!

                if meme_id:
                    self._seen_ids.add(meme_id.lower())
                if filename:
                    self._seen_ids.add(filename.lower())
                    self._recent.append(filename)
                    self._last_shown_map[filename] = s_time

                # Backfill file_hash if empty and file is present on disk
                if not f_hash and filename and filename.lower() in disk_files:
                    try:
                        computed_hash = self.get_file_hash(disk_files[filename.lower()])
                        if computed_hash:
                            f_hash = computed_hash
                            backfilled_updates.append((computed_hash, meme_id))
                    except Exception:
                        pass

                if f_hash:
                    self._seen_hashes.add(f_hash.lower())

            if backfilled_updates:
                cursor.executemany(
                    "UPDATE seen_memes SET file_hash = ? WHERE meme_id = ?",
                    backfilled_updates,
                )
                conn.commit()
                logger.info(f"Backfilled {len(backfilled_updates)} meme content hashes in SQLite history.")

            conn.close()

            logger.info(
                f"Loaded {len(self._seen_ids)} lifetime seen memes and "
                f"{len(self._seen_hashes)} content hashes from database "
                f"(never_repeat={self.never_repeat}, cooloff={self.repeat_cooloff_days}d)."
            )
        except Exception as e:
            logger.warning(f"Could not load meme history from DB: {e}")

    @property
    def seen_ids(self) -> set[str]:
        """Return the set of all canonical meme IDs ever seen."""
        return self._seen_ids

    @property
    def seen_hashes(self) -> set[str]:
        """Return the set of all image content hashes ever seen."""
        return self._seen_hashes

    def get_file_hash(self, path: Union[str, Path]) -> str:
        """Cached file hash computation."""
        key = str(path)
        if key not in self._hash_cache:
            self._hash_cache[key] = compute_file_hash(path)
        return self._hash_cache[key]

    def migrate_old_folders(self):
        """Migrate old vibe folder names to new human-readable ones."""
        old_to_new = {
            "SYNTAX_RAGE": "fighting-the-code",
            "DEEP_FOCUS": "in-the-zone",
            "PROCRASTINATING": "just-wandering",
            "LAZY_BROWSING": "lost-in-the-scroll",
            "COFFEE_BREAK": "the-great-pause",
        }
        for old_name, new_name in old_to_new.items():
            old_folder = self.meme_dir / old_name
            new_folder = self.meme_dir / new_name
            if old_folder.exists() and old_folder.is_dir():
                new_folder.mkdir(parents=True, exist_ok=True)
                for item in old_folder.iterdir():
                    if item.is_file():
                        dest = new_folder / item.name
                        if not dest.exists():
                            item.rename(dest)
                try:
                    old_folder.rmdir()
                except OSError:
                    pass

        # Also delete old README.txt so it can be regenerated with new folder names
        readme_path = self.meme_dir / "README.txt"
        if readme_path.exists():
            try:
                content = readme_path.read_text(encoding="utf-8")
                if "SYNTAX_RAGE/" in content:
                    readme_path.unlink()
            except Exception:
                pass

    def _ensure_folders(self):
        """Create the meme directory tree if it doesn't exist."""
        self.migrate_old_folders()

        for vibe in Vibe:
            folder = self.meme_dir / VIBE_FOLDER_NAMES[vibe]
            folder.mkdir(parents=True, exist_ok=True)

        # Write a README if the root is freshly created
        readme_path = self.meme_dir / "README.txt"
        if not readme_path.exists():
            readme_path.write_text(MEME_README_TEXT, encoding="utf-8")
            logger.info(f"Created meme directory structure at: {self.meme_dir}")

    def get_meme_count(self) -> dict[str, int]:
        """Return the number of memes available per vibe folder across active pack and local directory."""
        counts = {}
        active_pack = self.pack_manager.get_active_pack() if self.pack_manager else None

        for vibe in Vibe:
            folder_name = VIBE_FOLDER_NAMES[vibe]
            folder = self.meme_dir / folder_name
            local_count = 0
            if folder.exists():
                local_count = sum(
                    1 for f in folder.iterdir()
                    if f.is_file() and f.suffix.lower() in self.VALID_EXTENSIONS
                )
            pack_count = len(active_pack.get_memes(vibe)) if active_pack else 0
            counts[folder_name] = max(local_count, pack_count) if (local_count == 0 or pack_count == 0) else (local_count + pack_count)
        return counts

    def record_shown(self, current_time: float, meme_path: Optional[Path] = None):
        """Record that a meme was shown (e.g. from live search) and track it in lifetime history."""
        self._last_shown_time = current_time
        if meme_path:
            p = Path(meme_path)
            name = p.name
            self._recent.append(name)
            self._last_shown_map[name] = current_time

            cid = extract_canonical_id(name).lower()
            self._seen_ids.add(cid)
            self._seen_ids.add(name.lower())
            f_hash = self.get_file_hash(p).lower()
            if f_hash:
                self._seen_hashes.add(f_hash)

            if self.history_db:
                try:
                    import sqlite3
                    self.history_db.parent.mkdir(parents=True, exist_ok=True)
                    conn = sqlite3.connect(str(self.history_db), timeout=2.0)
                    conn.execute("""
                        CREATE TABLE IF NOT EXISTS seen_memes (
                            meme_id TEXT PRIMARY KEY,
                            file_hash TEXT,
                            filename TEXT,
                            shown_at REAL
                        )
                    """)
                    conn.execute(
                        "INSERT OR REPLACE INTO seen_memes (meme_id, file_hash, filename, shown_at) "
                        "VALUES (?, ?, ?, ?)",
                        (cid, f_hash, name, current_time),
                    )
                    conn.commit()
                    conn.close()
                except Exception as e:
                    logger.debug(f"Failed to persist seen meme {name}: {e}")

            # Auto-prune older seen memes from disk to keep storage bounded
            if self.max_seen_history_files and self.max_seen_history_files > 0:
                self.prune_seen_memes(max_retained=self.max_seen_history_files)

    def prune_seen_memes(self, max_retained: Optional[int] = None) -> int:
        """
        Purge older seen meme images from local disk storage only when max_retained > 0.
        Default max_seen_history_files = 0 keeps curated pack/local assets intact on disk.
        """
        if max_retained is None:
            max_retained = self.max_seen_history_files
        if not max_retained or max_retained <= 0:
            return 0
        if not self.history_db or not self.history_db.exists():
            return 0

        purged = 0
        try:
            import sqlite3
            conn = sqlite3.connect(str(self.history_db), timeout=2.0)
            try:
                cursor = conn.cursor()
                cursor.execute("SELECT filename FROM seen_memes ORDER BY shown_at DESC")
                seen_filenames = [row[0] for row in cursor.fetchall() if row[0] and isinstance(row[0], str)]
            finally:
                conn.close()

            if len(seen_filenames) <= max_retained:
                return 0

            keep_set = {f.lower() for f in seen_filenames[:max_retained] if f}
            candidates_to_purge = {f.lower() for f in seen_filenames[max_retained:] if f}

            if self.meme_dir.exists():
                for p in self.meme_dir.rglob("*"):
                    if not p.is_file() or p.suffix.lower() not in self.VALID_EXTENSIONS:
                        continue
                    name_lower = p.name.lower()
                    if name_lower in candidates_to_purge and name_lower not in keep_set:
                        try:
                            p.unlink()
                            purged += 1
                        except OSError:
                            pass

            if purged > 0:
                logger.info(f"🧹 Purged {purged} older seen memes from disk (retaining {max_retained} most recent).")
        except Exception as e:
            logger.debug(f"Error while pruning seen memes: {e}")

        return purged

    def record_feedback(self, meme_path: Optional[Union[str, Path]], reward: float) -> None:
        """
        Update implicit bandit preference weights from non-intrusive user signals
        (e.g., rapid dismiss <1s -> -1.0, hover/dwell -> +0.8).
        """
        if not meme_path:
            return
        name = Path(meme_path).name.lower()
        cid = extract_canonical_id(name).lower()
        prev = self._bandit_weights.get(cid, 0.0)
        # Bounded EMA update in [-0.5, +0.5]
        updated = max(-0.5, min(0.5, 0.7 * prev + 0.3 * float(reward)))
        self._bandit_weights[cid] = updated

    def _is_tone_safe(self, meta: Optional[dict[str, Any]]) -> bool:
        """Enforce non-judgmental / non-entertainment gate on annotated pack assets."""
        if not meta:
            return True
        tone = meta.get("tone_scores")
        if not isinstance(tone, dict):
            return True
        if float(tone.get("judgment_risk", 0.0)) > 0.35:
            return False
        if float(tone.get("entertainment_noise", 0.0)) > 0.45:
            return False
        if float(tone.get("neutrality", 1.0)) < 0.50:
            return False
        return True

    def _score_candidate(
        self,
        candidate: Path,
        meta: Optional[dict[str, Any]],
        target_vad: tuple[float, float, float],
        query_vec: Any,
        query_tokens: Optional[set[str]] = None,
    ) -> tuple[float, bool]:
        """
        Score a candidate meme using VAD proximity, MiniLM mirror_description similarity,
        situational token overlap, and implicit bandit preference. Returns (score, has_rich_metadata).
        """
        has_rich = False
        score_parts: list[float] = []

        if meta and isinstance(meta.get("vad"), dict):
            has_rich = True
            mv = meta["vad"]
            av = (
                float(mv.get("valence", target_vad[0])),
                float(mv.get("arousal", target_vad[1])),
                float(mv.get("dominance", target_vad[2])),
            )
            dist = math.sqrt(
                (target_vad[0] - av[0]) ** 2
                + (target_vad[1] - av[1]) ** 2
                + (target_vad[2] - av[2]) ** 2
            )
            vad_sim = max(0.0, 1.0 - (dist / 3.4641))
            score_parts.append(0.45 * vad_sim)

        if meta and query_tokens:
            meta_tokens = set(
                re.findall(
                    r"[a-z0-9]+",
                    " ".join([
                        str(meta.get("mirror_description", "")),
                        " ".join(meta.get("affect_tags", []) or []),
                        " ".join(meta.get("situational_triggers", []) or []),
                        str(meta.get("ocr_text", "")),
                    ]).lower(),
                )
            )
            if meta_tokens:
                has_rich = True
                overlap = len(query_tokens & meta_tokens) / max(1, min(len(query_tokens), 6))
                score_parts.append(0.25 * min(1.0, overlap))

        if query_vec is not None and self.embed_fn is not None and meta:
            text_parts = [
                str(meta.get("mirror_description", "")),
                " ".join(meta.get("affect_tags", []) or []),
                " ".join(meta.get("situational_triggers", []) or []),
                str(meta.get("ocr_text", "")),
                str(meta.get("caption", "")),
            ]
            meta_text = " ".join(p for p in text_parts if p).strip()
            if meta_text:
                has_rich = True
                cache_key = f"{candidate.name.lower()}::{meta_text[:80]}"
                m_vec = self._meta_embed_cache.get(cache_key)
                if m_vec is None:
                    m_vec = self.embed_fn(meta_text)
                    if m_vec is not None:
                        self._meta_embed_cache[cache_key] = m_vec
                if m_vec is not None:
                    try:
                        cos_sim = float(sum(float(a) * float(b) for a, b in zip(query_vec, m_vec)))
                        score_parts.append(0.55 * max(0.0, min(1.0, (cos_sim + 1.0) / 2.0)))
                    except Exception:
                        pass

        cid = extract_canonical_id(candidate.name).lower()
        bandit_bonus = self._bandit_weights.get(cid, 0.0) * 0.20

        if not score_parts:
            return (0.50 + bandit_bonus + random.uniform(0.0, 0.05)), False

        total = sum(score_parts) + bandit_bonus
        return total, has_rich

    def get_meme(
        self,
        vibe: Vibe,
        current_time: float,
        cooldown: Optional[float] = None,
        context: Optional[Any] = None,
        ocr_text: str = "",
        vad_state: Optional[tuple[float, float, float]] = None,
        confidence: float = 1.0,
        state_entropy: float = 0.0,
    ) -> Optional[Path]:
        """
        Select an accurate meme for the given vibe using dual-space VAD + semantic matching
        and two-gate selective abstention.

        Args:
            vibe: The classified vibe tag.
            current_time: Current Unix timestamp (time.time()).
            cooldown: Optional custom cooldown override in seconds.
            context: Optional WindowContext for situational matching.
            ocr_text: Optional OCR text for semantic matching.
            vad_state: Optional continuous (valence, arousal, dominance) tuple.
            confidence: Classifier confidence in [0, 1] (Gate 1 abstains if < 0.45).
            state_entropy: Normalized state entropy in [0, 1] (Gate 1 abstains if > 0.90).

        Returns:
            Path to a meme image, or None if on cooldown, abstained, or empty.
        """
        self.last_selected_metadata = None

        # Gate 1: State confidence / entropy abstention
        if confidence < 0.45 or state_entropy > 0.90:
            logger.debug(f"Gate 1 abstention for {vibe.value} (conf={confidence:.2f}, entropy={state_entropy:.2f}).")
            return None

        # Cooldown check — don't spam the user
        check_cooldown = self.cooldown if cooldown is None else cooldown
        if current_time - self._last_shown_time < check_cooldown:
            logger.debug(
                f"Meme on cooldown ({check_cooldown}s). "
                f"Next eligible in {check_cooldown - (current_time - self._last_shown_time):.0f}s."
            )
            return None

        folder_name = VIBE_FOLDER_NAMES[vibe]
        folder = self.meme_dir / folder_name

        candidates: list[Path] = []
        seen_names: set[str] = set()
        asset_meta_map: dict[str, dict[str, Any]] = {}

        active_pack = self.pack_manager.get_active_pack() if self.pack_manager else None
        if active_pack:
            if hasattr(active_pack, "get_asset_metadata"):
                asset_meta_map.update(active_pack.get_asset_metadata(vibe))
            for m in active_pack.get_memes(vibe):
                if m.name.lower() not in seen_names and self._is_tone_safe(asset_meta_map.get(m.name.lower())):
                    candidates.append(m)
                    seen_names.add(m.name.lower())

        # Merge local folder candidates (do not let active_pack shadow user/local memes)
        if folder.exists():
            for f in folder.iterdir():
                if f.is_file() and f.suffix.lower() in self.VALID_EXTENSIONS and f.name.lower() not in seen_names:
                    candidates.append(f)
                    seen_names.add(f.name.lower())

        # Supplement from bundled pack if needed
        if not candidates and self.pack_manager:
            bundled = self.pack_manager.get_pack("vihara-core-default")
            if bundled and bundled != active_pack:
                if hasattr(bundled, "get_asset_metadata"):
                    asset_meta_map.update(bundled.get_asset_metadata(vibe))
                for m in bundled.get_memes(vibe):
                    if m.name.lower() not in seen_names and self._is_tone_safe(asset_meta_map.get(m.name.lower())):
                        candidates.append(m)
                        seen_names.add(m.name.lower())

        if not candidates and not self.never_repeat:
            logger.info(
                f"No memes found in {folder}. "
                f"Add images to {folder} to enable memes for {vibe.value}."
            )
            return None

        if self.never_repeat:
            cooloff_cutoff = 0.0
            if self.repeat_cooloff_days and self.repeat_cooloff_days > 0:
                cooloff_cutoff = current_time - (self.repeat_cooloff_days * 86400.0)

            def _is_meme_seen(c_path: Path) -> bool:
                cid = extract_canonical_id(c_path.name).lower()
                cname = c_path.name.lower()
                chash = self.get_file_hash(c_path).lower() if self.get_file_hash(c_path) else ""

                seen = (
                    cid in self._seen_ids
                    or cname in self._seen_ids
                    or (bool(chash) and chash in self._seen_hashes)
                )
                if not seen:
                    return False

                if cooloff_cutoff > 0:
                    last_shown = self._last_shown_map.get(cname, self._last_shown_map.get(cid, 0.0))
                    if 0 < last_shown < cooloff_cutoff:
                        return False

                return True

            eligible = [c for c in candidates if not _is_meme_seen(c)]

            if len(eligible) <= 4 and hasattr(self, "_on_low_inventory") and self._on_low_inventory:
                try:
                    self._on_low_inventory(vibe)
                except Exception:
                    pass

            if not eligible:
                # Search strictly compatible affinity clusters only (symmetric exclusions)
                affinity_vibes = VIBE_AFFINITY_CLUSTERS.get(vibe, [])
                incompatible = INCOMPATIBLE_BORROWING.get(vibe, set())

                candidate_vibes = [v for v in affinity_vibes if v not in incompatible]
                candidate_vibes += [v for v in Vibe if v != vibe and v not in candidate_vibes and v not in incompatible]

                other_unseen = []
                for other_vibe in candidate_vibes:
                    ov_folder = self.meme_dir / VIBE_FOLDER_NAMES[other_vibe]
                    ov_candidates = []
                    if active_pack:
                        if hasattr(active_pack, "get_asset_metadata"):
                            asset_meta_map.update(active_pack.get_asset_metadata(other_vibe))
                        ov_candidates.extend(active_pack.get_memes(other_vibe))
                    if ov_folder.exists():
                        ov_candidates.extend([
                            f for f in ov_folder.iterdir()
                            if f.is_file() and f.suffix.lower() in self.VALID_EXTENSIONS
                        ])
                    for oc in ov_candidates:
                        if not _is_meme_seen(oc) and self._is_tone_safe(asset_meta_map.get(oc.name.lower())):
                            other_unseen.append(oc)
                    if other_unseen:
                        break

                if other_unseen:
                    logger.info(
                        f"Vibe {vibe.value} local unseen candidates exhausted — "
                        f"borrowing from compatible affinity pool ({len(other_unseen)} available)."
                    )
                    eligible = other_unseen
                else:
                    logger.info(
                        f"All unseen memes for {vibe.value} and compatible affinity cluster exhausted. "
                        f"Zero-repeat active — falling back to text reflection."
                    )
                    return None
        else:
            recent_names = list(self._recent)
            candidate_names = {c.name for c in candidates}
            recent_candidates = [name for name in recent_names[-60:] if name in candidate_names]
            max_forbid = min(len(candidates) - 1, 60) if len(candidates) > 1 else 0
            forbidden_candidates = set(recent_candidates[-max_forbid:]) if max_forbid > 0 else set()

            eligible = [c for c in candidates if c.name not in forbidden_candidates]
            if not eligible:
                eligible = candidates

        # Dual-space semantic + VAD ranking
        target_vad = vad_state or VIBE_VAD_ANCHORS.get(vibe, (0.0, 0.0, 0.0))
        ctx_parts = [vibe.value.replace("_", " ")]
        if context is not None:
            if getattr(context, "subject", ""):
                ctx_parts.append(str(context.subject))
            if getattr(context, "category", ""):
                ctx_parts.append(str(context.category))
        if ocr_text:
            ctx_parts.append(ocr_text[:200])
        query_text = " ".join(p for p in ctx_parts if p).strip()
        query_tokens = set(re.findall(r"[a-z0-9]+", query_text.lower())) if query_text else None

        query_vec = None
        if self.embed_fn is not None and query_text:
            try:
                query_vec = self.embed_fn(query_text)
            except Exception:
                query_vec = None

        scored: list[tuple[float, bool, Path]] = []
        for c in eligible:
            meta = asset_meta_map.get(c.name.lower())
            s, has_rich = self._score_candidate(c, meta, target_vad, query_vec, query_tokens=query_tokens)
            scored.append((s, has_rich, c))

        scored.sort(key=lambda x: x[0], reverse=True)
        best_score, best_has_rich, chosen = scored[0]

        # Gate 2: Selective abstention when rich metadata is present and fit is below threshold
        if best_has_rich and (context is not None or ocr_text) and best_score < self.fit_threshold:
            logger.info(
                f"Gate 2 abstention for {vibe.value}: best fit {best_score:.3f} < {self.fit_threshold:.2f}."
            )
            return None

        self.last_selected_metadata = asset_meta_map.get(chosen.name.lower())
        self.record_shown(current_time, chosen)
        logger.info(
            f"Selected meme: {chosen.name} for vibe {vibe.value} "
            f"(score={best_score:.3f}, never_repeat={self.never_repeat})"
        )
        return chosen
