"""Find websites for places OpenStreetMap has none for, using Overture Maps places.

Usage: python scripts/websites.py overture.geojson places.json websites.json   (find and check)
       python scripts/websites.py apply places.json websites.json              (add to places.json)

websites.json keeps every match, good or bad, for review.
A site is only used when it opens, stays on a sensible address and names the shop.
Likely addresses to try for unmatched shops are in scripts/site_candidates.json, by shop name.
Hand-checked answers live in scripts/site_overrides.json: a URL to use, or null for "no site".
"""
import html, json, re, socket, sys, unicodedata, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path

from refresh import miles, web

# Words that don't identify a shop by themselves
GENERIC = set("""the a and of at in on n austin tx texas atx north south east west central downtown domain
bar pub cafe coffee shop house restaurant grill kitchen food co company llc inc salon spa nails nail hair barber
barbershop studio gym fitness yoga pilates crossfit massage bakery donuts donut pizza tacos taco bbq store""".split())
NOT_OWN_SITE = re.compile(
    r"(^|\.)(facebook|instagram|yelp|twitter|x|tiktok|youtube|linktr|google|goo|bit|tripadvisor|doordash|ubereats|"
    r"grubhub|postmates|seamless|opentable|foursquare|mapquest|yellowpages|whitepages|groupon|classpass|whatsapp|"
    r"hub|jotform|cafesplanet|bestcafes|cafecityguide|dinehere|placeweb|posh|mryum|meandu|ticketliquidator|heb)\.[a-z.]+$", re.I)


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


# Expired addresses are often for sale or taken over by gambling sites
TAKEN_OVER = re.compile(r"domain (name )?(is |may be )?for sale|<title>[^<]*(\.(com|net|org) (is )?for sale|namebright)|buy this domain|parked (free|domain)|hugedomains|sedoparking|"
                        r"\b(togel|slot gacor|judi online|situs|bandar|casino online)\b", re.I)


def host(url):
    return re.sub(r"^https?://(www\.)?([^/:?#]+).*", r"\2", url.lower())


def look(url, name):
    """Open a site and say what we saw: ok, gone, blocked, taken over or doesn't name the shop."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; Rooted link check; github.com/hawlzlawlz/rooted)"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            final, page = r.geturl(), r.read(1_500_000).decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return {"saw": "gone" if e.code in (404, 410) else "blocked", "landsOn": url, "austin": False}
    except Exception as e:
        # Only a missing domain is surely gone. Anything else may be a slow day.
        missing = isinstance(getattr(e, "reason", None), socket.gaierror)
        return {"saw": "gone" if missing else "unreachable", "landsOn": url, "austin": False}
    text = html.unescape(re.sub(r"(?s)<(script|style)\b(?![^>]*ld\+json).*?</\1>", " ", page))
    squashed = "".join(words(re.sub(r"<[^>]+>", " ", text) + " " + " ".join(re.findall(r'(?:content|alt|title)="([^"]*)"', text))))
    mine = [w for w in words(name) if w not in GENERIC] or words(name)
    if TAKEN_OVER.search(text):
        saw = "taken over"
    elif "".join(mine) in squashed or "".join(words(name)) in squashed or "".join(mine) in "".join(words(host(final))):
        saw = "ok"
    else:
        saw = "doesn't name the shop"
    title = re.search(r"(?is)<title[^>]*>(.*?)</title>", page)
    if saw == "taken over":
        saw += ": " + TAKEN_OVER.search(text)[0]
    return {"saw": saw, "title": " ".join(html.unescape(title[1]).split())[:90] if title else "", "landsOn": final, "austin": bool(re.search(r"austin|\b787\d\d\b|\b512\b", text, re.I))}


def main(src, places_file, out):
    data = json.loads(Path(places_file).read_text(encoding="utf-8"))
    overrides = json.loads((Path(__file__).parent / "site_overrides.json").read_text(encoding="utf-8"))

    # OpenStreetMap's own links can be out of date too
    links = {p["website"]: p["name"] for p in data["places"] if p.get("website")}
    with ThreadPoolExecutor(16) as ex:
        seen = dict(zip(links, ex.map(lambda u: look(u, links[u]), links)))
        again = [u for u in links if seen[u]["saw"] == "gone"]
        seen.update(zip(again, ex.map(lambda u: look(u, links[u]), again)))
    # An old page on a working site: use the homepage instead
    home = {u: re.match(r"https?://[^/]+/?", u)[0] for u in links if seen[u]["saw"] == "gone"}
    home = {u: h for u, h in home.items() if h.rstrip("/") != u.rstrip("/")}
    moved = {u: h for u, v, h in zip(home, map(lambda u: look(home[u], links[u]), home), home.values()) if v["saw"] == "ok"}
    removed = [{"name": links[u], "website": u, "useInstead": moved.get(u), **v} for u, v in seen.items() if v["saw"].startswith(("gone", "taken over"))]
    bad = {m["website"] for m in removed if not m["useInstead"]}
    print(f"{len(links)} links from OpenStreetMap checked, {len(bad)} gone or taken over, {len(moved)} switched to the homepage")

    has = lambda p: p.get("website") and p["website"] not in bad
    named = {p["name"] for p in data["places"] if has(p)}
    todo = [p for p in data["places"] if not has(p) and p["name"] not in named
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
    matched = {m["id"] for m in found}
    guesses = json.loads((Path(__file__).parent / "site_candidates.json").read_text(encoding="utf-8"))
    tries = [{"id": p["id"], "name": p["name"], "address": p.get("address"), "match": "likely address", "website": u}
             for p in todo for u in guesses.get(p["name"], [])]
    with ThreadPoolExecutor(8) as ex:
        for m, seen in zip(found + tries, ex.map(lambda m: look(m["website"], m["name"]), found + tries)):
            m.update(seen)
            # A site that blocks scripts can't be read, so its address has to name the shop instead
            mine = "".join(w for w in words(m["name"]) if w not in GENERIC)
            named = len(mine) > 4 and mine in "".join(words(host(m["website"])))
            m["ok"] = (m["saw"] == "ok" or m["saw"] == "blocked" and named) if "score" in m else m["saw"] == "ok" and m["austin"]
    found += [m for m in tries if m["saw"] not in ("gone", "unreachable")]
    found.sort(key=lambda m: (m["name"].lower(), m["id"], not m["ok"]))
    print(f"{len(todo)} without a website, {len(pool)} Overture places with one, {len(matched)} matched, "
          f"{len({m['id'] for m in found if m['ok']})} shops with a site that checks out")
    Path(out).write_text(json.dumps({"removed": removed, "found": found}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def apply(places_file, found_file):
    """Take out dead links and add the checked websites to places.json."""
    data = json.loads(Path(places_file).read_text(encoding="utf-8"))
    checked = json.loads(Path(found_file).read_text(encoding="utf-8"))
    bad = {m["website"]: m["useInstead"] for m in checked["removed"]}
    sites = {m["id"]: m["website"] for m in reversed(checked["found"]) if m["ok"]}
    overrides = json.loads((Path(__file__).parent / "site_overrides.json").read_text(encoding="utf-8"))
    sites.update({k: v["website"] for k, v in overrides.items()})
    added = 0
    for p in data["places"]:
        if p.get("website") in bad:
            p["website"] = bad[p["website"]]
            if not p["website"]:
                del p["website"]
        if not p.get("website") and sites.get(p["id"]):
            p["website"] = sites[p["id"]]
            added += 1
    print(f"{added} websites added")
    Path(places_file).write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    apply(*sys.argv[2:4]) if sys.argv[1] == "apply" else main(*sys.argv[1:4])
