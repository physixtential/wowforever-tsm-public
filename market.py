"""Turn the saved TSM snapshots into the market page's data.

    python market.py DATA_DIR OUT_DIR

DATA_DIR holds realm/normal-alliance/<epoch>.csv.gz and region/us/<epoch>.csv.gz
(what fetch.py saves). Writes into OUT_DIR:

    market.json   prices over time for the items that trade, raid kits, findings
    all.json      the latest numbers of every item, for search

Standard library only, so the GitHub Action needs nothing installed. Prices are
in copper throughout.
"""

import csv
import gzip
import json
import statistics
import sys
from bisect import bisect_left
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
DAY = 86400
AH_CUT = 0.05  # what the faction auction house keeps of a sale
HISTORY_ITEMS = 600  # items charted beyond the baskets, by gold traded a day
JOKE = 10  # a price this many times the item's median is no real offer
MIN_PAST = 15  # snapshots of its own past an item needs to be ranked against
HIGH, LOW = 0.8, 0.2  # the top and bottom fifth of an item's own past
MATCH = 5 * 3600  # a snapshot this close to the wanted time stands for it
HORIZON = 3 * DAY  # how far ahead the high/low rule is checked
FLIP_RATIO = 0.7  # a deal asks at most this share of the item's usual price
FLIP_MIN_SOLD = 3  # and the item sells at least this many a day in the region
FLIP_MIN_RATE = 0.3  # with at least this share of auctions selling
WEEK_ZONE = timezone(timedelta(hours=-5))  # US Eastern, winter


def number(text):
    """A CSV number, or None when TSM has no value (blank or zero)."""
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def load(folder):
    """[(epoch, {item id: row})], oldest first. A damaged file is skipped."""
    out = []
    for path in sorted(Path(folder).glob("*.csv.gz"), key=lambda p: int(p.name.split(".")[0])):
        try:
            with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
                rows = {int(r["itemId"]): r for r in csv.DictReader(f)}
        except (OSError, EOFError, ValueError, KeyError) as e:
            print(f"skipped {path.name}: {type(e).__name__}: {e}")
            continue
        out.append((int(path.name.split(".")[0]), rows))
    return out


def price(row):
    """What the item goes for right now: TSM's recent price, else the lowest buyout."""
    if not row:
        return None
    return number(row.get("recent")) or number(row.get("minBuyout"))


def clean(series):
    """The series without joke listings: a price JOKE times the item's own median
    means the auction house held nothing real, so it counts as no price."""
    real = [p for p in series if p]
    if not real:
        return series
    most = JOKE * statistics.median(real)
    return [p if p and p <= most else None for p in series]


def rank(past, now):
    """The share of an item's own past prices below `now`, 0 to 1, or None."""
    past = [p for p in past if p]
    if now is None or len(past) < MIN_PAST:
        return None
    return sum(p < now for p in past) / len(past)


def nearest(times, when):
    """Index of the snapshot closest to `when`, or None if none is close enough."""
    k = bisect_left(times, when)
    best = min((j for j in (k - 1, k) if 0 <= j < len(times)), key=lambda j: abs(times[j] - when), default=None)
    return best if best is not None and abs(times[best] - when) <= MATCH else None


def change(times, series, back):
    """Relative change over the last `back` seconds, or None."""
    j = nearest(times, times[-1] - back)
    if j is None or j == len(times) - 1 or not series[-1] or not series[j]:
        return None
    return series[-1] / series[j] - 1


def check_rule(times, history):
    """What happened after an item stood high or low against its own past.

    Each snapshot at least ten days in is judged only on what came before it,
    then compared with the price three days later. The samples overlap and come
    from one market in one month: this is a description, not a forecast.
    """
    moves = {"high": [], "middle": [], "low": []}
    for k, t in enumerate(times):
        if t - times[0] < 10 * DAY:
            continue
        j = nearest(times, t + HORIZON)
        if j is None or j <= k:
            continue
        for series in history.values():
            if not series[k] or not series[j]:
                continue
            place = rank(series[:k], series[k])
            if place is None:
                continue
            name = "high" if place >= HIGH else "low" if place <= LOW else "middle"
            moves[name].append(series[j] / series[k] - 1)
    return {
        name: {"n": len(v), "median": statistics.median(v), "down": sum(x < 0 for x in v) / len(v)}
        for name, v in moves.items()
        if v
    }


def week_rhythm(times, history):
    """How each weekday's prices compare with the week around it.

    Per snapshot: the median over items of price / (that item's mean over the
    seven days centred on it). Then the mean by weekday, and how many of the
    separate weeks agree with its sign.
    """
    by_day = {d: {} for d in range(7)}
    for k, t in enumerate(times):
        if t - times[0] < 3.5 * DAY or times[-1] - t < 3.5 * DAY:
            continue  # needs a whole week around it
        window = [j for j, u in enumerate(times) if abs(u - t) <= 3.5 * DAY]
        ratios = []
        for series in history.values():
            near = [series[j] for j in window if series[j]]
            if series[k] and len(near) >= 5:
                ratios.append(series[k] / (sum(near) / len(near)) - 1)
        if ratios:
            local = datetime.fromtimestamp(t, WEEK_ZONE)
            by_day[local.weekday()].setdefault(local.isocalendar()[1], []).append(statistics.median(ratios))
    out = []
    for d in range(7):
        weeks = [sum(v) / len(v) for v in by_day[d].values()]
        if weeks:
            mean = sum(weeks) / len(weeks)
            out.append(
                {"day": d, "mean": mean, "weeks": len(weeks), "agree": sum((w < 0) == (mean < 0) for w in weeks)}
            )
        else:
            out.append({"day": d, "mean": None, "weeks": 0, "agree": 0})
    return out


def find_flips(realm, region, history, limit=40):
    """Listings far under what the item usually goes for here, that also sell."""
    out = []
    for item, row in realm.items():
        lowest, reg = number(row.get("minBuyout")), region.get(item)
        series = history.get(item)
        if not lowest or not reg or not series:
            continue
        week = [p for p in series[-15:-1] if p]  # about the last week, without now
        sold, rate, sale = (number(reg.get(k)) for k in ("soldPerDay", "saleRate", "avgSalePrice"))
        if len(week) < 5 or not sold or not rate or not sale:
            continue
        # The lower of what it goes for here and what the region really pays.
        usual = min(statistics.median(week), sale)
        if lowest > FLIP_RATIO * usual or sold < FLIP_MIN_SOLD or rate < FLIP_MIN_RATE:
            continue
        profit = (1 - AH_CUT) * usual - lowest
        out.append(
            {
                "id": item,
                "buy": round(lowest),
                "usual": round(usual),
                "profit": round(profit),
                "rate": rate,
                "sold": sold,
            }
        )
    out.sort(key=lambda f: -f["profit"] * f["rate"])
    return out[:limit]


def craft_margins(recipes, latest):
    """Reagents against the finished item, after the auction cut."""
    out = []
    for r in recipes:
        parts = [(i, n, latest.get(i)) for i, n in r["from"]]
        sells = latest.get(r["item"])
        if sells is None or any(p is None for _, _, p in parts):
            continue
        cost = sum(n * p for _, n, p in parts) / r.get("makes", 1)
        out.append(
            {
                "id": r["item"],
                "prof": r["prof"],
                "cost": round(cost),
                "sells": round(sells),
                "margin": round((1 - AH_CUT) * sells - cost),
                "from": r["from"],
                "cooldown": bool(r.get("cooldown")),
            }
        )
    out.sort(key=lambda c: -c["margin"])
    return out


def build(realm, region, baskets, names=None):
    names = dict(names or {})
    for _, rows in region + realm:
        for i, r in rows.items():
            if r.get("name"):
                names[i] = r["name"]
    times = [t for t, _ in realm]
    now, reg = realm[-1][1], (region[-1][1] if region else {})

    def traded(i):
        r = reg.get(i, {})
        return (number(r.get("soldPerDay")) or 0) * (number(r.get("avgSalePrice")) or 0)

    kits, panels = baskets["kits"], baskets["panels"]
    recipes = baskets["recipes"]["list"]
    wanted = [i for group in (*kits.values(), *panels.values()) for i in group["items"]]
    wanted += [i for r in recipes for i in (r["item"], *(x for x, _ in r["from"]))]
    wanted += sorted((i for i in now if traded(i) > 0), key=traded, reverse=True)[:HISTORY_ITEMS]
    wanted = list(dict.fromkeys(wanted))
    history = {i: clean([price(rows.get(i)) for _, rows in realm]) for i in wanted}
    # The rule and the weekly rhythm are read off items that trade every day.
    steady = {i: s for i, s in history.items() if (number(reg.get(i, {}).get("soldPerDay")) or 0) >= 5}

    items = []
    for i in wanted:
        series, r = history[i], reg.get(i, {})
        if not any(series):
            continue
        place = rank(series[:-1], series[-1])
        items.append(
            {
                "id": i,
                "name": names.get(i, f"Item {i}"),
                "p": [round(p) if p else None for p in series],
                "place": None if place is None else round(place, 3),
                "d1": _r(change(times, series, DAY)),
                "d7": _r(change(times, series, 7 * DAY)),
                "sold": number(r.get("soldPerDay")),
                "rate": number(r.get("saleRate")),
                "sale": number(r.get("avgSalePrice")),
            }
        )

    def total(ids):
        """Cost of one of each, carrying a missing price over from the snapshot before."""
        out, last = [], {}
        for k in range(len(times)):
            for i in ids:
                if history.get(i) and history[i][k]:
                    last[i] = history[i][k]
            out.append(round(sum(last[i] for i in ids)) if all(i in last for i in ids) else None)
        return out

    kit_rows = []
    for key, kit in kits.items():
        series = total(kit["items"])
        place = rank(series[:-1], series[-1])
        kit_rows.append(
            {
                "key": key,
                "label": kit["label"],
                "items": kit["items"],
                "p": series,
                "place": None if place is None else round(place, 3),
                "d1": _r(change(times, series, DAY)),
                "d7": _r(change(times, series, 7 * DAY)),
            }
        )

    latest = {i: s[-1] for i, s in history.items()}
    market = {
        "schema": 1,
        "updated": times[-1],
        "region": region[-1][0] if region else None,
        "times": times,
        "items": items,
        "kits": kit_rows,
        "panels": [{"key": k, "label": v["label"], "items": v["items"]} for k, v in panels.items()],
        "rule": check_rule(times, steady),
        "week": week_rhythm(times, steady),
        "steady": len(steady),
        "flips": find_flips(now, reg, history),
        "crafts": craft_margins(recipes, latest),
        "crafts_about": baskets["recipes"]["about"],
    }
    everything = [
        [
            i,
            names.get(i, f"Item {i}"),
            _i(now.get(i, {}).get("minBuyout")),
            _i(now.get(i, {}).get("marketValue")),
            number(reg.get(i, {}).get("saleRate")),
            number(reg.get(i, {}).get("soldPerDay")),
        ]
        for i in sorted(set(now) | set(reg))
    ]
    return market, everything


def _r(x):
    return None if x is None else round(x, 4)


def _i(text):
    value = number(text)
    return None if value is None else round(value)


def main(data_dir, out_dir):
    data, out = Path(data_dir), Path(out_dir)
    realm, region = load(data / "realm/normal-alliance"), load(data / "region/us")
    if not realm:
        raise SystemExit("no realm snapshots found")
    baskets = json.loads((HERE / "baskets.json").read_text(encoding="utf-8"))
    names_file = HERE / "names.json"  # names TSM leaves blank
    names = (
        {int(k): v for k, v in json.loads(names_file.read_text(encoding="utf-8")).items()}
        if names_file.exists()
        else {}
    )
    market, everything = build(realm, region, baskets, names)
    out.mkdir(parents=True, exist_ok=True)
    dump = lambda x: json.dumps(x, separators=(",", ":"), ensure_ascii=False)
    (out / "market.json").write_text(dump(market), encoding="utf-8")
    (out / "all.json").write_text(dump(everything), encoding="utf-8")
    print(f"{len(realm)} snapshots, {len(market['items'])} items charted, {len(everything)} searchable")
    return market


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2])
