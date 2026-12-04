# Vihara 🪞

> *"The tool is a mirror, not a judge."*

**Vihara** is an open-source, privacy-first desktop mirror and mindfulness catalyst for people who do lonely computer work.

When you spend long hours alone in front of a screen:
1. You hit friction (syntax errors, writer's block, fatigue) and unconsciously slide into rabbit holes or doomscrolling.
2. Nobody is around to notice, so minutes slip into hours.

Traditional productivity tools try to solve this with coercion: blocking websites, locking your screen, or assigning judgmental productivity scores. But when software tries to parent you, you rebel—opening incognito, switching to your phone, or uninstalling the blocker.

**Vihara takes the opposite approach: a neutral, non-judgmental mirror of your present state.**

Running unobtrusively in your Windows system tray, Vihara observes local typing/mouse dynamics and active window context. When you are in genuine flow or in a meeting, it stays silent. When friction, drift, or scrolling sets in, a subtle corner toast slides in with a fitting reaction meme and a calm observational reflection—no judgment, no productivity scores, no entertainment clutter.

---

## 🧠 Dual-Tier On-Device Intelligence

Vihara operates without any cloud dependencies, telemetry servers, or account logins. Its semantic perception engine runs entirely locally using a calibrated dual-tier inference architecture:

```
                  ┌───────────────────────────────────────────────┐
                  │          Active Window / Telemetry            │
                  └──────────────────────┬────────────────────────┘
                                         │
                    Is Active Work & Dwell < 5 min?
                                    /         \
                             [YES] /           \ [NO]
                                  ▼             ▼
                     Defer to ML Classifier    Deterministic Rules Engine
                                  │             (Regex, App Titles, Velocity)
                                  │                      │
                                  ├──────────────────────┘
                                  ▼
                     ┌─────────────────────────┐
                     │ Option B: ONNXBrain     │  all-MiniLM-L6-v2 (21.9 MB)
                     │ (Semantic Transformer)  │  Cosine Vibe Centroid Anchors
                     └────────────┬────────────┘
                                  │ (Fallback if onnxruntime unavailable)
                                  ▼
                     ┌─────────────────────────┐
                     │ Option A: MicroBrain    │  Linear Feature Classifier (<500 KB)
                     │ (Zero-Dep Classifier)   │  Pure Python, 0% CPU, Instant
                     └────────────┬────────────┘
                                  │
                                  ▼
                     ┌─────────────────────────┐
                     │ Final Calibrated Vibe   │  (12 Behavioral Archetypes)
                     └─────────────────────────┘
```

1. **Option B (Primary) — Quantized MiniLM-L6 ONNX Semantic Brain (`bihari.onnx_brain`)**:
   - Embeds window headers, terminal process names, and volatile screen titles into a 384-dimensional semantic manifold in ~10–15ms.
   - Computes cosine similarity against multi-prototype vibe anchors across 12 behavioral archetypes.
   - Bundles a pure-Python fallback WordPiece tokenizer for zero external wheel dependencies.
2. **Option A (Instant Fallback) — MicroBrain 2.0 (`bihari.micro_model`)**:
   - An ultra-compact (<500 KB) sparse linear classifier trained directly on workspace interactions.
   - Pure Python with 0% idle CPU and zero external library requirements.
3. **Deterministic Rules & Telemetry Fusion**:
   - Fast paths for unambiguous developer tools (PowerShell, Windows Terminal, VS Code, Git).
   - Social media guardrails that distinguish technical learning posts from mindless scrolling.

---

## 🔄 Curated Pack & Dual-Space Meme Matching

- **Curated Default Pack (~9.1 MB)**: `packs/default.lucidpack` ships 28 visually vetted, tone-safe reaction assets across all 12 vibes, annotated with continuous **Valence–Arousal–Dominance (VAD)** coordinates, `mirror_description`, `situational_triggers`, and `tone_scores`.
- **Dual-Space Semantic + VAD Retrieval**: `MemeRetriever` (`bihari/memes.py`) ranks candidate memes using VAD proximity, situational token overlap, and `all-MiniLM-L6-v2` (`semantic_brain.onnx`) embeddings, with two-gate selective abstention (falling back to a text-only reflection when confidence or fit is low).
- **LRU Rotation & Opt-In Online Fetch**: By default (`never_repeat = false`, `online_fetch = false`), Vihara rotates cleanly through local and pack memes without running dry or making outbound network requests. Online Reddit search is strictly opt-in from the tray menu or Settings window.
- **Implicit Calibration**: Non-intrusive hover/enlarge vs. rapid `<1s` dismiss signals tune local bandit weights without prompts, ratings, or streaks.

---

## 🔒 Radical Privacy Guarantees

Desktop focus tools require absolute honesty regarding what they touch:

- **Zero Keylogging**: `KeyboardTracker` (`bihari/spy.py`) records **only monotonic timestamps** (`time.monotonic()`) and backspace counts in rolling 30-second sliding windows. Key characters and virtual keycodes are never captured or logged.
- **Hashed History Persistence**: `VibeLogger` (`bihari/logger.py`) hashes window titles (`title_sha256:...`) before writing to `vibe_history.db` and prunes logs after 30 days.
- **Active Flow & Meeting Protection**: Flow gate suppresses interruptions during sustained flow (`typing_speed > 50`, `backspace_rate < 0.08`, `dwell_minutes >= 10.0`), and active `COMMS_APPS` / meeting windows are suppressed before ML fallback.
- **Privacy-Gated Volatile Screen Context**: Native Windows Media OCR (`bihari/ocr.py`) enforces `PrivacyFilter` before capture, inspects only a narrow non-DM header/player band in volatile RAM, and never writes screenshots to disk.
- **100% Offline by Default**: `online_fetch = false` by default—zero outbound HTTP requests unless explicitly enabled by the user.

---

## 4 Categories × 12 Behavioral Archetypes

| Category | Archetype | Trigger Conditions | Mirror Behavior |
| :--- | :--- | :--- | :--- |
| 🔥 **Intensity** | `FLOW_STATE` | Sustained keystrokes, terminal commands, active coding | **Muted.** Deep work is never disturbed. |
| | `GRINDING` | Continuous high-velocity typing across extended sessions | Acknowledges the sustained grit. |
| | `BURNOUT_APPROACHING` | Extended continuous hours, erratic cadence | Gently suggests water, stretching, or stepping back. |
| 😤 **Frustration** | `SYNTAX_RAGE` | Rapid backspace bursts, rewriting identical lines | Intervenes before frustration breaks the flow. |
| | `HELP_SEEKING` | Rapid browsing across Stack Overflow, documentation | Validates the search for answers. |
| | `MOUNTING_FRICTION` | Frantic app cycling (>15 window switches/min) | Highlights restlessness with warmth. |
| 😴 **Avoidance** | `WANDERING` | Drifting from developer tools to Wikipedia/articles | Mirrors the scenic route taken. |
| | `LOST_IN_SCROLL` | Sustained dwell on algorithmic feeds or video feeds | Pulls subject into context: *"Invested in: {subject}"*. |
| | `TAB_BUTTERFLY` | Rapid cycling across 30+ browser tabs | Surfaces the scatter before minutes turn to hours. |
| ☕ **Downtime** | `STILLNESS` | Idle desktop, hands off keyboard | Respects the pause—epiphany or rest. |
| | `MEETING_RECOVERY` | Post-Zoom/Teams blank stare | Gives executive faculties space to decompress. |
| | `AFTERNOON_DRIFT` | 2:30 PM circadian slump | Normalizes the natural biological dip. |

---

## 🚀 Quick Start

### Option 1: Standalone Windows App (No Python Required)

1. Download the latest standalone release archive from the [Releases](https://github.com/raushan-cmd-RAJ/becoming-a-bihari/releases) page.
2. Extract and launch `vihara.exe`.
3. Vihara will quietly appear in your Windows system tray (**🪞** / **V**).

> [!NOTE]
> **Windows SmartScreen**: Because Vihara is an independent open-source project without a paid corporate EV certificate, Windows SmartScreen may show an "Unrecognized app" prompt on initial launch. Click **More info → Run anyway**. You can inspect and build every line of source code yourself.

### Option 2: Run from Source (Developers)

Requires Python 3.10+ on Windows 10/11:

```bash
# Clone the repository
git clone https://github.com/raushan-cmd-RAJ/becoming-a-bihari.git
cd becoming-a-bihari

# Install dependencies
pip install -r requirements.txt

# Run the application
python -m bihari
```

Right-click the tray icon to:
- **Show Test Reflection Now**: Test the current toast overlay and vibe classification.
- **Open Meme Folder**: Access or customize your local reaction library.
- **Online Fetch: Off / On**: Toggle opt-in live search directly from the tray.
- **Settings…**: Open the native Settings window (persists to `%LOCALAPPDATA%\Vihara\config.toml` and hot-reloads without restarting).
- **Pause / Resume**: Temporarily suspend or reactivate notifications.
- **Quit**: Gracefully exit the background daemon.

---

## ⚙️ Configuration (`config.toml`)

Customize Vihara via **Tray → Settings…** (saved to `%LOCALAPPDATA%\Vihara\config.toml`) or by editing `config.toml`:

```toml
[general]
poll_interval_ms = 500
meme_cooldown_seconds = 300
social_cooldown_seconds = 60
idle_timeout_seconds = 300
never_repeat = false
repeat_cooloff_days = 30
max_seen_history_files = 0

[inference]
use_laya = true
confidence_threshold = 0.55

[privacy]
blocked_apps = ["KeePassXC.exe", "1Password.exe", "Bitwarden.exe"]
blocked_title_keywords = ["bank", "sign in", "login", "password", "confidential", "inbox", "dm", "messages"]

[display]
duration_ms = 4000
width = 380
height = 320
opacity = 0.95

[fetcher]
online_fetch = false
```

---

## 🧪 Testing

Run the full automated test suite (verifying detection heuristics, ONNX inference, MicroBrain fallback, zero-repeat mechanics, and privacy filters):

```bash
pytest tests/
```

---

## 📄 License

MIT License — free and open source. Built with care for anyone working long hours at a screen.
