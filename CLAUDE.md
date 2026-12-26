# Forever market watch

Saves TSM's public price files and builds a page from them. Read `STATUS.md` for where it stands.

- The `data` branch is rewritten as one commit by the snapshot job. Never commit to it by hand.
- `fetch.py` feeds the owner's PC tool as well: keep the folder names and the `<epoch>.csv.gz` naming.
- `market.py` uses the standard library only and works in copper. Test with `python -m unittest discover tests`.
- What is shown (raid sets, groups, recipes) lives in `baskets.json`, not in code. The raid sets are the owner's picks.
- Every claim on the page carries how much data is behind it. Do not state a pattern the numbers do not show.
- `site/index.html` is one file. Check it at 390 px and 1200 px, light and dark.

## Wrapping up

When the owner says "wrap up", and at the end of a longer stretch of work: bring `STATUS.md` up to date, commit and push to a branch.
Then update this project's record in the owner's private Claude artifact "Project hub", document `projects/market-watch`: `next`, `state`,
`updated` (the date) and one line in `log`. Say so if you cannot reach it.
