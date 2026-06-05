# Agent Project — Command Cheat Sheet

Mini = `Jonathans-Mac-mini.local` (where everything RUNS).
MacBook Pro = dev machine (where you edit + git push).
**Always run `hostname` first** to confirm which machine you're on.

---

## MacBook Pro — dev / deploy flow (edit here, push, pull on mini)

```bash
ssh mini                                 # connect to the Mac mini

# from your local clone of a repo (e.g. sailing-agent):
cd ~/path/to/sailing-agent
mv ~/Downloads/<file> .                  # drop new/updated files in
git status                               # review changes
git add <files>
git commit -m "message"
git push
```

---

## Mac mini — pull + run the tools

```bash
hostname                                 # expect: Jonathans-Mac-mini.local
cd ~/projects/sailing-agent
git pull                                 # get pushed changes
source .venv/bin/activate                # activate the project venv

# sailing tools
python3 wind.py --spot "Coron"
python3 wind.py --spot "El Nido" --when tomorrow --json
python3 wind.py --lat 13.50 --lon 120.95 --json
python3 wind.py --list
python3 passage.py --from "Anilao" --to "Puerto Galera"
python3 passage.py --from "13.50,120.95" --to "12.01,120.20" --json
```

---

## Mac mini — OpenClaw gateway & sessions

```bash
openclaw tui                             # open the TUI client; then type /new for a FRESH session
openclaw logs --follow                   # watch live logs (Ctrl-C to stop)
openclaw gateway restart                 # apply config changes (see kickstart caveat below)
openclaw onboard                         # re-run setup wizard ("Review and update")
openclaw doctor                          # health check
openclaw doctor --fix                    # repair autostart/service issues
```

After ANY config/model/skill change: restart the gateway **and** start a fresh
`/new` session, then confirm the status bar shows the right model before testing.

---

## Mac mini — config & model (Claude Haiku 4.5)

```bash
openclaw models set anthropic/claude-haiku-4-5          # set active model
openclaw config get models.providers.anthropic.models  # view registered models

# register a provider model (needs id AND name):
openclaw config set models.providers.anthropic.models '[{"id":"claude-haiku-4-5","name":"Claude Haiku 4.5"}]'

# force the agent to use the local tool instead of web search:
openclaw config set tools.deny '["group:web"]'
openclaw config get tools
```

---

## Mac mini — skills (the deployed SKILL.md the agent actually reads)

Deployed skill lives at `~/.openclaw/skills/<name>/SKILL.md` — SEPARATE from the
repo copy (`sailor.md`). `git pull` does NOT update it. It needs the YAML header
(`name`/`description`) and the **absolute-path** command form.

```bash
head -5 ~/.openclaw/skills/sailing/SKILL.md     # check header
tail -25 ~/.openclaw/skills/sailing/SKILL.md    # check the bottom landed
nano ~/.openclaw/skills/sailing/SKILL.md        # edit by hand

# absolute-path command form used inside the deployed skill:
# /Users/jonathannicolas/projects/sailing-agent/.venv/bin/python3 \
#   /Users/jonathannicolas/projects/sailing-agent/wind.py --spot "SPOT_NAME" --when WHEN --json
```

---

## Mac mini — keep it always-on (power)

```bash
sudo pmset -a sleep 0 disksleep 0 womp 1 autorestart 1   # never sleep, wake on net, auto-restart
pmset -g | grep -iE "sleep|womp|autorestart"             # verify; sleep should read 0
```

---

## Mac mini — service / recovery (launchd)

```bash
launchctl list | grep openclaw                           # is ai.openclaw.gateway loaded?
openclaw gateway autostart enable                        # auto-start at login + restart on crash
launchctl kickstart -k gui/$(id -u)/ai.openclaw.gateway  # PREFERRED way to bounce the gateway
```

Caveat: do **not** use `openclaw gateway stop` — it unloads the service and
disables auto-restart. Use the `kickstart` line above instead.

---

## Mac mini — finance agent (NEXT chat)

```bash
# new project folder (or git clone a new repo)
cd ~/projects/finance-agent
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# test the read-only tool live (confirms yfinance fetches real quotes)
python3 stocks.py --brief
python3 stocks.py --ticker NVDA --json
python3 stocks.py --check-alerts --json
```

Then: new Telegram bot via @BotFather → register a 2nd OpenClaw agent with the
`trader.md` skill (YAML header + absolute-path command form) → OpenClaw cron
running `stocks.py --check-alerts` on a schedule for proactive alerts.

---

## Gotchas worth remembering
- Run `hostname` first; all agent work happens on the mini.
- Resumed TUI sessions keep the OLD model — always `/new` after changes.
- Deployed `SKILL.md` ≠ repo `sailor.md`; update the deployed one separately.
- Ignore Warp's auto-suggested commands; run yours plainly.
- `stocks.py` uses keyless yfinance; `fetch_quote()` is the one place to swap in
  a free market-data API key if it gets flaky. Keep broker keys OFF this box.
