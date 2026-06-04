# sailor-agent

A simple sailing-conditions advisor for Philippine waters. Ask it about a spot
and it pulls live wind + wave data and replies with a **GO / CAUTION / NO-GO**
call. Built as a tool for an [OpenClaw](https://docs.openclaw.ai) agent you
control from Telegram, but it also runs fine on its own from the command line.

> **Planning aid, not an authority.** This uses two weather APIs. It does not
> know tides, currents, reef hazards, or storm warnings. Always check official
> **PAGASA** marine bulletins and local harbor / coast guard advice before you
> sail. Thresholds suit a small recreational boat — your vessel and crew set
> the real limits.

---

## What it does

```
python3 wind.py --spot "Coron"
python3 wind.py --spot "El Nido" --when tomorrow
python3 wind.py --lat 13.50 --lon 120.95 --when today --json
python3 wind.py --list
```

- `--spot` — a known spot by name (see `--list`).
- `--lat` / `--lon` — coordinates for anywhere in PH waters.
- `--when` — `now` (default), `today`, or `tomorrow`.
- `--json` — structured output (what the agent reads). Default is human text.

Data comes from the free, keyless [Open-Meteo](https://open-meteo.com)
forecast + marine APIs.

---

## Requirements

- Python 3.9+
- `requests` (installed via `requirements.txt`)

---

## A. Test it locally on your MacBook Pro

Do this first — fastest feedback loop, no mini needed.

```bash
cd sailor-agent
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python3 wind.py --spot "Coron"
python3 wind.py --spot "El Nido" --when tomorrow --json
```

If you see conditions and a GO/CAUTION/NO-GO line, it works.

---

## B. Push it to GitHub (from your MacBook Pro)

1. Create an **empty** repo on github.com named `sailor-agent` (don't add a
   README or .gitignore — keep it empty so the first push is clean).

2. In the project folder:

   ```bash
   cd sailor-agent
   git init
   git add .
   git commit -m "Initial commit: sailor-agent"
   git branch -M main
   git remote add origin https://github.com/YOUR_USERNAME/sailor-agent.git
   git push -u origin main
   ```

3. If prompted for a password, GitHub no longer accepts your account password —
   use a **Personal Access Token** (GitHub → Settings → Developer settings →
   Personal access tokens → generate one with `repo` scope) as the password,
   or install the GitHub CLI and run `gh auth login`.

The `.venv/` and `.env` are git-ignored, so no dependencies or secrets get
committed.

---

## C. Clone and run it on the Mac mini

SSH into the mini, then:

```bash
git clone https://github.com/YOUR_USERNAME/sailor-agent.git
cd sailor-agent
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python3 wind.py --spot "Boracay"
```

Same output as on your laptop = the pipeline works.

To pull future updates after you push from the laptop:

```bash
cd sailor-agent && git pull
```

---

## D. Wire it into OpenClaw (on the mini)

The agent persona and tool instructions live in [`skill/sailor.md`](skill/sailor.md).

1. Make sure the tool runs inside the venv (the agent must call
   `python3 wind.py ... --json` with dependencies available). The simplest
   robust approach is an absolute path to the venv's Python, e.g.
   `/Users/jonathannicolas/sailor-agent/.venv/bin/python3`.
2. Register `sailor.md` as a skill / load it as the agent's instructions.
   **OpenClaw's exact skill format can change between versions — confirm the
   current method at https://docs.openclaw.ai before wiring.**
3. From Telegram, message your bot: *"conditions at Coron right now?"* and
   confirm it calls the tool and replies.

---

## E. Tuning

All go/no-go thresholds live in one clearly-marked block near the top of
`wind.py`:

```python
WIND_CAUTION_KT = 15
WIND_NOGO_KT = 22
GUST_NOGO_KT = 30
WAVE_CAUTION_M = 1.0
WAVE_NOGO_M = 2.0
```

Add spots in `spots.py`.

---

## Ideas to extend later

- Real tide heights (needs a paid/keyed source).
- A passage planner between two spots.
- Monsoon-season awareness (Amihan vs Habagat).
