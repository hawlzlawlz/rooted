"""Find websites for places OpenStreetMap has none for, using Overture Maps places.

Usage: python scripts/websites.py overture.geojson places.json websites.json [--apply]

Writes every match to websites.json for review. With --apply, also adds them to places.json.
Hand-checked answers live in scripts/site_overrides.json: a URL to use, or null for "no site".
"""
import json, re, sys, unicodedata, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path

from refresh import miles, web

# Words that don't identify a shop by themselves
GENERIC = set("""the a and of at in on n austin tx texas atx north south east west central downtown domain
bar cafe coffee shop house restaurant grill kitchen food co company llc inc salon spa nails nail hair barber
barbershop studio gym fitness yoga pilates crossfit massage bakery donuts donut pizza tacos taco bbq store""".split())
NOT_OWN_SITE = re.compile(
    r"(^|\.)(facebook|instagram|yelp|twitter|x|tiktok|youtube|linktr|google|goo|bit|tripadvisor|doordash|ubereats|"
    r"grubhub|postmates|seamless|opentable|foursquare|mapquest|yellowpages|groupon|classpass|whatsapp)\.[a-z.]+$", re.I)


def words(name):
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z0-9]+", re.sub(r"['’]", "", name).replace("&", " "))


def score(p, q):
    """How sure we are that p (ours) and q (Overture) are the same shop, 0 to 1."""
    d = miles((p["lat"], p["lon"]), (q["lat"], q["lon"]))
    number = re.match(r"\d+", p.get("address") or "")
    same_door = bool(number and re.match(number[0] + r"\b", q["address"] or ""))
    if d > (0.3 if same_door else 0.12):
        return 0
    a, b = words(p["name"]), words(q["name"])
    ka, kb = set(a) - GENERIC, set(b) - GENERIC
    if "".join(a) == "".join(b):
        return 1 if ka or same_door else 0.5
    if not ka or not kb:
        return 0
    ratio = SequenceMatcher(None, "".join(a), "".join(b)).ratio()
    if ka == kb:
        return 0.95
    if (ka < kb or kb < ka) and (same_door or d < 0.05):
        return 0.8 if len(min(ka, kb, key=len)) > 1 or same_door else 0.7
    return ratio if ratio >= 0.85 else 0


def alive(url):
    """False only when the site is clearly gone. Sites that block scripts count as alive."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; Rooted link check; github.com/hawlzlawlz/rooted)"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return True, r.geturl()
    except urllib.error.HTTPError as e:
        return e.code not in (404, 410), url
    except urllib.error.URLError as e:
        return "Name or service" not in str(e) and "No address" not in str(e) and "refused" not in str(e), url
    except Exception:
        return True, url


def main(src, places_file, out, apply):
    data = json.loads(Path(places_file).read_text(encoding="utf-8"))
    overrides = json.loads((Path(__file__).parent / "site_overrides.json").read_text(encoding="utf-8"))
    named = {p["name"] for p in data["places"] if p.get("website")}
    todo = [p for p in data["places"] if not p.get("website") and p["name"] not in named
            and (p.get("hours") or p["category"] == "fitness") and p["id"] not in overrides]

    pool = []
    for f in json.loads(Path(src).read_text(encoding="utf-8"))["features"]:
        x = f["properties"]
        sites = [u for u in map(web, x.get("websites") or []) if u and not NOT_OWN_SITE.search(re.sub(r"^https?://([^/:?#]+).*", r"\1", u))]
        name = (x.get("names") or {}).get("primary")
        if name and sites and x.get("operating_status") != "permanently_closed":
            addr = (x.get("addresses") or [{}])[0].get("freeform") or ""
            pool.append({"name": name, "address": addr, "site": sites[0], "confidence": x.get("confidence") or 0,
                         "lon": f["geometry"]["coordinates"][0], "lat": f["geometry"]["coordinates"][1]})

    found = []
    for p in todo:
        near = [q for q in pool if abs(q["lat"] - p["lat"]) < 0.005 and abs(q["lon"] - p["lon"]) < 0.006]
        s, _, q = max(((score(p, q), q["confidence"], q) for q in near), key=lambda x: x[:2], default=(0, 0, None))
        if s >= 0.7:
            found.append({"id": p["id"], "name": p["name"], "address": p.get("address"), "match": q["name"],
                          "matchAddress": q["address"], "score": round(s, 2), "website": q["site"]})
    with ThreadPoolExecutor(8) as ex:
        for m, (ok, final) in zip(found, ex.map(lambda m: alive(m["website"]), found)):
            m["ok"], m["landsOn"] = ok, final
    print(f"{len(todo)} without a website, {len(pool)} Overture places with one, {len(found)} matched, "
          f"{sum(m['ok'] for m in found)} with a working site")
    Path(out).write_text(json.dumps(found, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    if apply:
        sites = {m["id"]: m["website"] for m in found if m["ok"]}
        sites.update(overrides)
        for p in data["places"]:
            if p["id"] in sites:
                p.pop("website", None)
                if sites[p["id"]]:
                    p["website"] = sites[p["id"]]
        Path(places_file).write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:4], "--apply" in sys.argv)
