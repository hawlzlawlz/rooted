"""Build places.json for Rooted from an OpenStreetMap extract of Austin.

Usage: python scripts/refresh.py Austin.osm.pbf places.json
"""
import json, math, re, sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import osmium

CENTER = (30.2672, -97.7431)  # downtown Austin
MAX_MILES = 12
MAX_SAME_NAME = 4   # a name seen more often than this is treated as a chain
MIN_PLACES = 100    # fewer than this means the source data is broken

# OSM tag -> (Rooted category, label, emoji)
TYPES = {
    ("amenity", "restaurant"): ("food", "Restaurant", "🍽️"),
    ("amenity", "fast_food"): ("food", "Counter-service food", "🌮"),
    ("amenity", "ice_cream"): ("food", "Ice cream", "🍦"),
    ("shop", "bakery"): ("food", "Bakery", "🥐"),
    ("shop", "deli"): ("food", "Deli", "🥪"),
    ("shop", "pastry"): ("food", "Pastry shop", "🧁"),
    ("shop", "chocolate"): ("food", "Chocolate shop", "🍫"),
    ("amenity", "cafe"): ("coffee", "Cafe", "☕"),
    ("shop", "coffee"): ("coffee", "Coffee shop", "☕"),
    ("shop", "tea"): ("coffee", "Tea shop", "🍵"),
    ("amenity", "bar"): ("drinks", "Bar", "🍸"),
    ("amenity", "pub"): ("drinks", "Pub", "🍺"),
    ("amenity", "biergarten"): ("drinks", "Beer garden", "🍺"),
    ("craft", "brewery"): ("drinks", "Brewery", "🍺"),
    ("craft", "winery"): ("drinks", "Winery", "🍷"),
    ("craft", "distillery"): ("drinks", "Distillery", "🥃"),
    ("shop", "books"): ("shop", "Bookstore", "📚"),
    ("shop", "music"): ("shop", "Record shop", "🎵"),
    ("shop", "musical_instrument"): ("shop", "Instrument shop", "🎸"),
    ("shop", "gift"): ("shop", "Gift shop", "🎁"),
    ("shop", "florist"): ("shop", "Florist", "💐"),
    ("shop", "garden_centre"): ("shop", "Plant shop", "🪴"),
    ("shop", "clothes"): ("shop", "Clothing shop", "👗"),
    ("shop", "second_hand"): ("thrift", "Second-hand shop", "🧥"),
    ("shop", "antiques"): ("thrift", "Antiques", "🕰️"),
    ("shop", "art"): ("shop", "Art shop", "🎨"),
    ("shop", "craft"): ("shop", "Craft shop", "🧶"),
    ("shop", "jewelry"): ("shop", "Jeweler", "💍"),
    ("shop", "toys"): ("shop", "Toy shop", "🧸"),
    ("shop", "games"): ("shop", "Game shop", "🎲"),
    ("shop", "bicycle"): ("shop", "Bike shop", "🚲"),
    ("shop", "pet"): ("shop", "Pet shop", "🐾"),
    ("shop", "wine"): ("shop", "Wine shop", "🍷"),
    ("shop", "cheese"): ("shop", "Cheese shop", "🧀"),
    ("shop", "butcher"): ("shop", "Butcher", "🥩"),
    ("shop", "hairdresser"): ("service", "Hair salon or barber", "💈"),
    ("shop", "beauty"): ("service", "Beauty salon", "💅"),
    ("shop", "tattoo"): ("service", "Tattoo studio", "🖋️"),
    ("shop", "tailor"): ("service", "Tailor", "🧵"),
    ("shop", "shoe_repair"): ("service", "Shoe repair", "👞"),
    ("shop", "pet_grooming"): ("service", "Pet groomer", "🐩"),
    ("craft", "shoemaker"): ("service", "Shoemaker", "👞"),
    ("shop", "charity"): ("thrift", "Thrift store", "🧥"),
    ("shop", "comics"): ("shop", "Comic shop", "💥"),
    ("shop", "stationery"): ("shop", "Stationery shop", "✏️"),
    ("shop", "shoes"): ("shop", "Shoe shop", "👞"),
    ("shop", "leather"): ("shop", "Leather shop", "👜"),
    ("shop", "bag"): ("shop", "Bag shop", "👜"),
    ("shop", "fashion_accessories"): ("shop", "Accessories shop", "🧣"),
    ("shop", "candles"): ("shop", "Candle shop", "🕯️"),
    ("shop", "herbalist"): ("shop", "Herb shop", "🌿"),
    ("shop", "cosmetics"): ("shop", "Beauty supply shop", "🧴"),
    ("shop", "pottery"): ("shop", "Pottery shop", "🏺"),
    ("shop", "furniture"): ("shop", "Furniture shop", "🪑"),
    ("shop", "interior_decoration"): ("shop", "Home decor shop", "🏠"),
    ("shop", "frame"): ("service", "Framing shop", "🖼️"),
    ("shop", "farm"): ("shop", "Farm stand", "🥕"),
    ("amenity", "marketplace"): ("shop", "Market", "🧺"),
    ("shop", "confectionery"): ("food", "Sweets shop", "🍬"),
    ("amenity", "nightclub"): ("drinks", "Nightclub", "🪩"),
    ("shop", "massage"): ("service", "Massage studio", "💆"),
}

FITNESS = {
    "pilates": ("Pilates studio", "🤸"), "yoga": ("Yoga studio", "🧘"), "climbing": ("Climbing gym", "🧗"),
    "bouldering": ("Climbing gym", "🧗"), "boxing": ("Boxing gym", "🥊"), "kickboxing": ("Boxing gym", "🥊"),
    "martial_arts": ("Martial arts studio", "🥋"), "karate": ("Martial arts studio", "🥋"),
    "judo": ("Martial arts studio", "🥋"), "taekwondo": ("Martial arts studio", "🥋"),
    "jiu-jitsu": ("Martial arts studio", "🥋"), "brazilian_jiu-jitsu": ("Martial arts studio", "🥋"),
    "aikido": ("Martial arts studio", "🥋"), "dance": ("Dance studio", "💃"), "cycling": ("Cycling studio", "🚴"),
    "gymnastics": ("Gymnastics gym", "🤸"), "crossfit": ("Gym", "🏋️"), "fitness": ("Gym", "🏋️"),
    "weightlifting": ("Gym", "🏋️"), "barre": ("Barre studio", "🩰"),
}
# Building gyms are usually named like this and aren't open to the public
GENERIC_GYM = re.compile(r"(the )?(\w+ )?(fitness|exercise|workout|weight) ?(center|centre|room|area)|(the )?gym(nasium)?|yoga (room|studio)", re.I)


# Shops mapped as clothing or furniture that sell second-hand
MAYBE_THRIFT = ("clothes", "furniture", "shoes", "bag", "fashion_accessories", "interior_decoration")
THRIFT_NAME = re.compile(r"\b(thrift|vintage|consign\w*|resale|second ?hand|flea market)\b", re.I)


def thrift(t):
    if (t.get("shop") in MAYBE_THRIFT and (t.get("second_hand") in ("yes", "only") or THRIFT_NAME.search(t["name"]))) \
            or (t.get("amenity") == "marketplace" and THRIFT_NAME.search(t["name"])):
        return "thrift", "Vintage and resale", "🧥"
    return None


def fitness(t):
    leisure, amenity = t.get("leisure"), t.get("amenity")
    if amenity == "dojo":
        return "fitness", "Martial arts studio", "🥋"
    if amenity == "dancing_school" or leisure == "dance":
        return "fitness", "Dance studio", "💃"
    if leisure not in ("fitness_centre", "sports_centre"):
        return None
    if t.get("access") in ("private", "no", "customers", "permit") or GENERIC_GYM.fullmatch(t["name"].strip()):
        return None
    sports = [x.strip() for x in t.get("sport", "").split(";")]
    found = next((FITNESS[x] for x in sports if x in FITNESS), None)
    if not found and leisure == "fitness_centre":
        name = t["name"].lower()
        found = next((FITNESS[x] for x in ("pilates", "yoga", "climbing", "boxing", "barre") if x in name), ("Gym", "🏋️"))
    return ("fitness", *found) if found else None


def norm(name):
    return re.sub(r"[^a-z0-9]", "", name.lower())


def miles(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(h))


def web(url):
    url = (url or "").split(";")[0].strip()
    if url and "://" not in url:
        url = "https://" + url
    return url if re.match(r"https?://[^\s\"'<>]+$", url) else None


def position(obj):
    if obj.is_node():
        return (obj.location.lat, obj.location.lon) if obj.location.valid() else None
    pts = [(n.lat, n.lon) for n in obj.nodes if n.location.valid()]
    if not pts:
        return None
    return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)


def main(src, out):
    rules = json.loads((Path(__file__).parent / "overrides.json").read_text(encoding="utf-8"))
    hide = {norm(n) for n in rules["hide"]}
    keep = {norm(n) for n in rules["keep"]}
    # Details checked on a shop's own site, for places OpenStreetMap has wrong or incomplete
    fixes = json.loads((Path(__file__).parent / "fixes.json").read_text(encoding="utf-8"))
    places, stats, hidden = [], Counter(), Counter()

    for obj in osmium.FileProcessor(src).with_locations():
        if not (obj.is_node() or obj.is_way()) or "name" not in obj.tags:
            continue
        t = dict(obj.tags)
        # A cafe that is also a shop is listed by its amenity
        kind = thrift(t) or next((TYPES[(k, t[k])] for k in ("amenity", "craft", "shop")
                     if (k, t.get(k)) in TYPES), None) or fitness(t)
        pos = kind and position(obj)
        if not pos or miles(CENTER, pos) > MAX_MILES:
            continue
        stats["found"] += 1
        key = norm(t["name"])
        pid = ("node/" if obj.is_node() else "way/") + str(obj.id)
        branded = any(k in t for k in ("brand", "brand:wikidata", "brand:wikipedia"))
        if key in hide or pid in rules["hide"] or (branded and key not in keep):
            stats["chains"] += 1
            hidden[t["name"]] += 1
            continue
        street = " ".join(filter(None, (t.get("addr:housenumber"), t.get("addr:street"))))
        place = {
            "id": pid, "name": t["name"], "category": kind[0], "type": kind[1], "emoji": kind[2],
            "lat": round(pos[0], 5), "lon": round(pos[1], 5),
            "address": street or None,
            "hours": t.get("opening_hours"),
            "website": web(t.get("website") or t.get("contact:website")),
        }
        place.update(fixes.get(pid, {}))
        places.append({k: v for k, v in place.items() if v})

    # The same shop is sometimes mapped twice (a point and a building outline)
    unique = []
    for p in places:
        if any(norm(q["name"]) == norm(p["name"]) and miles((q["lat"], q["lon"]), (p["lat"], p["lon"])) < 0.05
               for q in unique if abs(q["lat"] - p["lat"]) < 0.001):
            stats["duplicates"] += 1
        else:
            unique.append(p)

    counts = Counter(norm(p["name"]) for p in unique)
    final = [p for p in unique if counts[norm(p["name"])] <= MAX_SAME_NAME or norm(p["name"]) in keep]
    stats["chains"] += len(unique) - len(final)
    hidden.update(p["name"] for p in unique if counts[norm(p["name"])] > MAX_SAME_NAME and norm(p["name"]) not in keep)
    print(f"{stats['found']} found, {stats['chains']} chain locations hidden, "
          f"{stats['duplicates']} duplicates merged, {len(final)} kept, "
          f"{sum('hours' in p for p in final)} with hours")
    if len(final) < MIN_PLACES:
        sys.exit(f"Only {len(final)} places. Keeping the old places.json.")
    # Local places OpenStreetMap is missing, until someone adds them there
    for x in json.loads((Path(__file__).parent / "extra.json").read_text(encoding="utf-8")):
        if not any(norm(p["name"]) == norm(x["name"]) and miles((p["lat"], p["lon"]), (x["lat"], x["lon"])) < 0.2 for p in final):
            final.append(x)
    final.sort(key=lambda p: p["id"])
    Path(out).write_text(json.dumps(
        {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
         "chainsHidden": stats["chains"], "places": final},
        ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # For review: wrongly hidden local shops can be added to "keep"
    Path(out).with_name("hidden.txt").write_text(
        "".join(f"{n}\t{c}\n" for n, c in sorted(hidden.items(), key=lambda x: x[0].lower())), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:3])
