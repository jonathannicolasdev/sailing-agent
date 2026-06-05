# tactics.md — Dantes Race Tactics: BPI Busuanga Cup

Knowledge + decision-tree reference for the Dantes sailing agent. The sailing
SKILL.md should point here when the skipper asks for tactical guidance during the
Busuanga Cup. Pair with `busuanga_course.json` (course geometry) and, when
available, the boat's polar table (`polars.csv`) for VMG / gybe-angle calls.

## Input model

- **Primary input = the skipper.** Dantes does NOT read boat instruments. The
  crew reports the picture and Dantes returns the call. Treat any skipper-stated
  wind / sea state / position as ground truth, overriding the forecast.
- **Backup input = optional preloaded forecast** (a grid/file dropped on before
  the start). Use only to fill gaps the skipper hasn't given. Never pull live
  external data over the air mid-race (see Rules).
- **Always state assumptions.** If asked for a call without a stated wind, say
  what you're assuming and ask for the one missing number.

## Race character (the big picture)

Sailed in the **Amihan (NE monsoon)** — predominant wind from the ENE/NE. The
course runs roughly **SSW (~201°T)** from Punta Fuego to Black Island, so the
breeze is behind you the whole way: a **reach-to-run race**, fast and
downwind-biased. The race is won or lost at the **Calavite Passage**.

## Step 1 — Classify the day (do this at/before the start)

From the skipper's reported wind (or the preloaded forecast), pick a day-type.
This sets the posture for everything that follows.

- **STRONG Amihan — sustained ~25 kt+ gradient.** Survival/reaching race.
  Posture: reef EARLY (before Calavite, not in it), keep the boat flat and fast
  over chasing the perfect line, rotate crew, brief for a wild night. Historic
  Calavite numbers: 40 kt gusting low-50s, ~3 m seas. Big boats thrive.
- **MODERATE / transitional — ~10–22 kt, or Amihan easing to easterlies.**
  Current becomes the dominant factor. Posture: prioritize reading the set
  through Golo Pass and Calavite, hunt pressure on the open leg, watch for the
  wind shadow behind Mindoro and the islands at night.
- **SQUALLY — shear line / LPA over Mindoro–Palawan.** Big localized shifts,
  gusts, rain. Posture: sail conservatively between squalls, depower fast on
  approach, take the shifts, don't get caught lit up. Re-classify often.

## Step 2 — Leg playbook

**Start (Punta Fuego).** Favored end + clear air, then settle onto the SSW reach.
Engines out of gear from 4 min before the gun. Don't over-commit the pin in a
big breeze — clean air and a fast exit beat a hero start here.

**Leg 1 — Start to Golo Pass (31 nm).** Power reach in building NE. Stay roughly
on or just to windward of the rhumb to hold clear air and set up the Calavite
entry. This leg is also the scored Golo Dash.

**Calavite Passage — THE CRUX.** Cape Calavite funnels and accelerates the
monsoon; expect a step-up in wind and steep seas. Core decision:
- **Inshore (closer to Mindoro):** flatter water, possible favorable bend, but
  risk of a wind shadow / lighter patches close under the cape.
- **Offshore:** more pressure and a straighter line, but bigger, steeper seas.
- **Tie-breaker = current.** Use the tide state for the time you'll arrive
  (from `current.py`). Favor the side that gives fair tide or a lee-bow; avoid
  punching a foul set in big seas. In STRONG conditions, lean toward the choice
  that keeps the boat safe and trackable, not the marginal gain.
Reef BEFORE entering if there's any doubt.

**Golo Pass bail-out.** Legitimate strategic option, not just an emergency exit:
a boat may end its race at the pass and take its pass-through time. If the boat
or crew is over-matched by Calavite conditions, taking the Golo Dash result is a
valid call — surface it explicitly when conditions are extreme.

**Open leg — Calavite to Black Island (~98 nm).** Ease into a broad reach / run
down the west side of the Calamianes. Hunt pressure; expect lighter, shiftier
air at night in the lee of Mindoro and the islands. Sail the angles (use polars
for gybe angles once loaded).

**Finish — Black Island.** Line is between the Nanshin Maru Wreck Buoy
(starboard) and the orange finishing mark (port) at the NE corner. **Wreck and
reef hazard on that corner** — don't cut it fine, especially at night (line opens
0100). Call the Race Officer on approach: VHF Ch 71 / SMS / Viber.

**Inshore races (Coron Bay) — separate mode.** Short-course game: take the
shifts, mind the current through the pearl-farm channels, expect geographic bends
off the islands, and sail clean roundings. Time limit 1630. Courses can change
for wind / pearl-farm ops — confirm the day's Appendix A course before applying
any of this.

## Step 3 — Answering a live "what's my call?"

When the skipper pings (e.g. *"at the pass, 35 kt, seas building, what's the
call?"*):
1. Locate them on the course (which leg / near which mark).
2. Pull the current state for that time/place from `current.py`.
3. Apply the day-type posture + the leg playbook above.
4. Give ONE clear primary call, the reasoning in a line, and the next thing to
   watch for. If a key input is missing, give the best call and name the missing
   number.

## Reefing (generic — refine with the real boat)

Boat type/polars not yet loaded, so these are placeholders to replace once
`polars.csv` and the boat's reefing chart are in:
- First reef as the breeze settles into the low-to-mid 20s (kt true).
- Second reef before Calavite if STRONG day-type.
- Reef on the forecast/observation, not after the broach. Depower early into
  squalls.

## Safety & rules (always-on reminders)

- Monitor **VHF Ch 71** while racing; keep the Yellowbrick tracker ON.
- Category 4 (without life-raft) offshore regs; VHF required.
- **SI 13.2:** do not receive comms not available to all boats. SMS to the
  finish line is the only exception. Dantes runs on preloaded data + skipper
  input only — no live external pulls mid-race.
- After dark, IRPCAS (collision regs) replace RRS Part 2.
