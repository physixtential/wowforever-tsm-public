---
name: Forever market watch
summary: Auction house prices for raid consumables on a phone-friendly page, built from TSM snapshots
state: working, live page needs one switch
updated: 2026-12-25
live: https://claude.ai/artifact/YVHG53ZbjpPBXyjryAtksR
next: Merge the branch, then set Settings > Pages > Source to GitHub Actions
---
# Status

**Where it stands.** The snapshot job runs as before. New on this branch: `market.py` turns 30 days of snapshots into a page that shows what a raid set costs per role, what is cheap, the cheapest weekday, crafting margins and deals. 14 tests pass. Checked in Chromium at 390, 720 and 1200 px, light and dark.

**What the data said on 25 December 2026** (87 snapshots, one market)

- A full raid set cost about 17g, the lowest in 30 days and 57% less than a week before. Black Lotus fell 65% in the same week. The cause is not known from this data.
- Items standing in the top fifth of their own past were a median 9.6% cheaper three days later (67% fell). Items in the bottom fifth rose only 1.3%.
- Saturday was 6.6% under the weekly average, in 3 of 3 weeks.

**Next**

1. Merge `claude/next-2027` and turn Pages on. The page then updates itself.
2. Confirm the Classic recipes in game and correct `baskets.json`. The crafting margins depend on them.
3. After two or three months of snapshots, check whether the Saturday dip holds. Keep more than 30 days first (`KEEP_DAYS` in `fetch.py`).

**Not done.** The publish workflow has not run: it needs to be on `main` with Pages on. The recipes are Classic ones. Prices are for one ruleset and faction.

**Resume with Claude.** Open this repository in Claude Code (CLI, web or app) and say: "Read STATUS.md and carry on with the next step."

## Log

- 2026-12-25: market page, findings, tests, publish workflow.
- 2026-11-19: snapshot job moved to every 5 minutes, repository made public.
