# Forever market watch

Auction house prices for WoW Forever (US, Normal ruleset, Alliance side): saved every few hours, and shown on a page that works on a phone.

**What the page answers**

- What one full set of raid consumables costs per role, and how that moved over 30 days.
- Which flasks, elixirs, potions, food, herbs and materials are cheap or dear against their own last 30 days.
- The cheapest day of the week, with how many weeks agree.
- Whether a high price tends to fall back (it does) and a low one to rise (hardly).
- Crafting margins, listings far under the usual price, and a search over every item.

## How it works

| Part | What it does |
|---|---|
| `fetch.py`, `.github/workflows/snapshot.yml` | Every 5 minutes, saves any new snapshot of TradeSkillMaster's free public files to the `data` branch: `realm/normal-alliance/<epoch>.csv.gz` and `region/us/<epoch>.csv.gz`. Keeps 30 days. |
| `market.py` | Turns those snapshots into `market.json` and `all.json`. Standard library only. |
| `baskets.json` | The raid sets, the groups and the recipes. Edit this to change what the page shows. |
| `site/index.html` | The page. One file, no build step. |
| `.github/workflows/site.yml` | Publishes the page after each new snapshot. |

The Market Watch on the owner's PC (`WoWForeverTSMHistory/public.py`) also pulls the snapshots, to fill the hours its own TSM downloads missed.

## Switch the live page on

Once this is on `main`: Settings, Pages, Source: **GitHub Actions**. The page then lives at `https://physixtential.github.io/wowforever-tsm-public/` and updates itself.

## Run it yourself

    git clone --depth 1 --branch data https://github.com/physixtential/wowforever-tsm-public data
    python market.py data site
    cd site && python -m http.server      # then open http://localhost:8000
    python -m unittest discover tests     # from the repository's top folder

## How the numbers are made

- **Price** is TSM's `recent`, or the lowest buyout when that is blank. A price ten times an item's own median is dropped as a joke listing.
- **Cheap or dear** is the share of the item's own earlier snapshots that were lower. Under 20% is low, over 80% is high.
- **Day of the week** compares each item with its own average over the seven days around it, then takes the middle item. US Eastern time.
- **Usual price** of a listing is the lower of its price here over the last week and what the region really pays.
- **Crafting** uses the Classic recipes. They are not confirmed for Forever.

One month from one market is little data. The page says how many weeks and checks stand behind each claim.

Source of the data: https://tradeskillmaster.com/public-data
