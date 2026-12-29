![Demo](demo-cover.gif)

# Neon Physics Starter — Free Python Physics Shorts Demo

**A one-command 1080×1920 physics weapon-battle YouTube Short renderer — 100% pure Python · zero AI credits · 1080×1920 @ 60fps.**

A single-file, code-only taste of the **Neon Physics Shorts Kit**: two glowing spheres,
**SWORD vs DAGGER**, one neon arena, a ~10-second duel with a K.O. slow-motion finish, a
procedurally synthesized soundtrack and an auto-generated vote endcard. Every frame is drawn
with Pillow, every sound is synthesized with NumPy — no image assets, no stock footage, no
generative-AI APIs.

---

## Quickstart

Requirements: **Python 3.10+** and **ffmpeg** on your PATH (built with libx264 + AAC).

```bash
git clone https://github.com/moontae0925-design/neon-physics-shorts-starter.git
cd neon-physics-shorts-starter
pip install -r requirements.txt
python starter_demo.py
# -> demo_battle.mp4  (1080x1920, 60 fps, ~10 s, H.264 + AAC)
```

Useful flags:

```bash
python starter_demo.py --sim-only          # instant match report, no video
python starter_demo.py --no-audio          # video only
python starter_demo.py --seed 7 --out my_fight.mp4
python starter_demo.py --crf 18            # higher quality (lower = better, default 20)
```

`--seed` is the starting point of the search: the demo simulates seeds from there until it finds
a real KO whose total length lands within ±0.6 s of the 10 s target, preferring livelier fights
(both weapons landing hits, parries happening).

---

## What's inside

| Path | What it is |
|---|---|
| `starter_demo.py` | Single-file demo engine: 60 Hz duel physics, frame renderer, soundtrack synth, seed picker and ffmpeg pipeline |
| `assets/fonts/Anton-Regular.ttf` + `OFL.txt` | Bundled Anton display font (SIL Open Font License 1.1) |
| `requirements.txt` | `numpy>=1.24`, `Pillow>=10.0` |
| `demo-cover.gif` | Animated preview of the actual `demo_battle.mp4` render |
| `LICENSE.txt` | Free demo license |

**What the demo does**

- **Deterministic 60 Hz physics** — steering, wall bounces, blade hits, parries, KO clock.
- **Two weapons with their own stats** — SWORD (ATK 5.0, slower, harder) and DAGGER (ATK 3.2, faster spin, quicker cooldown). Each landed hit grows ATK and spin.
- **Parry hit-stop** — when both blades cross at full extension the sim freezes for 0.10 s, sparks ring out and both balls are knocked back.
- **KO slow motion** — the last 0.8 simulation seconds play at 0.5× with a 1.22× zoom.
- **HUD & hook** — `WHO WINS?`, weapon matchup row, HP bars, ATK / spin read-outs, floating damage numbers.
- **Vote endcard** — `K.O.` → `<WINNER> WINS` → `COMMENT: SWORD or DAGGER!`.
- **Seamless loop** — the last 0.55 s crossfades back into the opening frame.
- **Procedural soundtrack** — pentatonic hit notes, per-weapon timbres, parry clang, KO boom + chime (NumPy only).
- **One-command ffmpeg pipeline** — raw frames → libx264 (yuv420p, CRF 20) + AAC 192 kbps 48 kHz, faststart MP4.

---

## Free demo vs. the full kits

| | This free demo | Neon Physics Shorts Kit — **$9** |
|---|---|---|
| Weapons | 2 (SWORD, DAGGER) | **29** code-drawn weapons, each with its own sound |
| Presets | 1 arena demo (10 s teaser) | **4** ready-to-render presets (10 s / 22 s / 24 s / 32 s) |
| Matchups & length | SWORD vs DAGGER, ~10 s | Any of 29×28 matchups, any target length |
| Source files | 1 file (`starter_demo.py`) | Full modular engine (`generate.py` + `engine/` + presets + README) |
| Extras | — | Aliases, custom CTA/tag text, `--list-weapons`, `--list-presets`, customisation guide |

### Full Kit upgrade table

| Product | Price | What you get | Link |
|---|---:|---|---|
| **Neon Physics Shorts Kit** | $9 | 29 weapons, 4 presets, full modular engine | https://neonphysicskit.gumroad.com/l/neon-physics-shorts-kit |
| **Flag Escape Shorts Kit** | $9 | 77-country flag race physics engine, 4 presets | https://neonphysicskit.gumroad.com/l/flag-escape-shorts-kit |
| **CyberFission Shorts Kit** | $9 | Ball-overflow physics engine — magnets, saws, gears, vortex | https://neonphysicskit.gumroad.com/l/cyberfission-shorts-kit |
| **All-in-One Shorts Suite** | $25 | All 4 products — the 3 engine kits + Creator OS ($42 value, 40% off) | https://neonphysicskit.gumroad.com/l/all-in-one-shorts-suite |

- 📦 **Free starter pack (same demo as this repo, zipped)** — $0:
  https://neonphysicskit.gumroad.com/l/free-python-physics-shorts-starter
- 📊 Also in the store: **Faceless Shorts Creator OS — $15** (offline dashboard + Excel tracker + retention playbook):
  https://neonphysicskit.gumroad.com/l/faceless-shorts-creator-os
- 🏠 Store home: https://neonphysicskit.gumroad.com

---

## ⭐ Star this repo & shape the next matchup

If this demo is useful to you, **please give the repo a ⭐ Star** — it helps other Python /
faceless-YouTube builders find it.

- **Want the next matchup?** Open an **Issue** with the title
  `Next matchup: <WEAPON A> vs <WEAPON B>` and add a sentence on why it would look good
  (e.g. `Next matchup: CHAINSAW vs LASER`).
- **Found a bug or have a feature idea?** Open an **Issue** with your OS, Python version and
  the error output — or tell us which weapon/stage should join the full kit.
- Every picked matchup idea is credited in the changelog.

---

## License (short version)

- ✅ Render **unlimited personal and commercial videos** (YouTube Shorts, TikTok, Reels, monetized channels) — no attribution, no revenue share.
- ✅ Modify the source for your own projects.
- ❌ Don't resell, share, publish or redistribute the source or a modified version as a template, starter kit, asset pack or competing product.
- Full terms in [`LICENSE.txt`](LICENSE.txt). Anton font is under the SIL Open Font License 1.1 ([`assets/fonts/OFL.txt`](assets/fonts/OFL.txt)).

---

## FAQ

**Do I need any AI credits, subscriptions or API keys?**
No. Every frame and every sound is generated locally by Python code.

**Why did the demo render a different seed than I passed?**
With the 10 s target, `--seed` is the starting point of the search. The demo keeps testing seeds until it finds a genuine KO whose total length matches the target.

**Can I add my own weapon or change the matchup?**
The free demo is intentionally limited to the SWORD vs DAGGER arena. The full **Neon Physics Shorts Kit** ships the modular engine, all 29 weapons, 4 presets and a customisation guide:
https://neonphysicskit.gumroad.com/l/neon-physics-shorts-kit

**The output looks stretched or the HUD is off — what happened?**
The layout is designed and tuned for 1080×1920 at 60 fps. Keep the canvas at its default size.

**Something doesn't run on my machine.**
Open an Issue with your OS, Python version and the error text, or reply to your Gumroad receipt email.
