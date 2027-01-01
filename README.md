# Rooted

Find local spots in Austin with the big chains filtered out.

**The problem:** search and map apps mix independent shops in with chains, so the local places are hard to spot.

**How it works**

1. Every Monday, a GitHub Action downloads the Austin map file from [BBBike](https://download.bbbike.org/osm/bbbike/Austin/), built from OpenStreetMap.
2. `scripts/refresh.py` picks out food, coffee, drinks, shops, thrift stores, services and fitness within 12 miles of downtown, and removes chains.
3. The results go in `places.json`, and the site reads that one file. If a refresh fails, the last good copy stays up.

**Key decisions**

- **Saved data, not live calls.** Shops change slowly. One download a week is fast for visitors and fair to a free, volunteer-run source.
- **Big Texas chains don't count as local,** even ones that started in Austin. Small Austin-area groups do.
- **Logos, with a fallback.** Brandfetch supplies logos by website address. Shops without one keep an emoji picture.
- **Every link is checked.** Each week `scripts/websites.py` opens every shop website. Links that are gone, or that now lead to a gambling or for-sale page, are removed, and missing ones are looked up in Overture Maps. `websites.json` shows each result.
- **No star ratings.** OpenStreetMap doesn't have them, and Rooted doesn't make them up.
- **No hours, no listing.** Shops without hours are left out, so every result can say if it's open. Fitness is the exception, since studios run on class times.
- **Everything shows first.** The page opens on all of Austin. Distances appear once someone shares a location or picks a neighborhood.
- **Your location stays with you.** Distance is worked out in the browser and never sent anywhere.
- **MVP scope:** names, types, hours and map links. Nothing else until those are solid.

**Known limits:** a chain is hidden if it is tagged as a brand, appears more than 4 times in the area, or is on the hide list. Some still slip through. Not showing up as a chain doesn't prove a shop is independently owned.

**Adding a logo:** put a square image in `photos/logos/`, then add the shop's name and file to `logos` in `photos.json`. It shows in place of Brandfetch's.

**Adding a photo:** put it in `photos/`, then add the place's id and file name to `photos.json`. Only use photos you took or have permission to use.

**Adding a missing place:** add it to `scripts/extra.json`. These were looked up by hand, so check them now and then.

**Fixing the list:** edit `scripts/overrides.json`.

- `hide`: names (or ids like `node/123`) to remove
- `keep`: names wrongly treated as chains

`hidden.txt` lists every name the filter removed and how many locations it had.

Then run **Actions > Refresh and publish > Run workflow**.

Some website links come from [Overture Maps](https://overturemaps.org) places data (CDLA Permissive 2.0 and Apache 2.0, including Foursquare).

Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), available under the ODbL.

Stock photos are from [Unsplash](https://unsplash.com/license). Photographers of the ones kept here: Dave Pullis, Irene Kredenets, Samantha Sheppard, Nataliia Hordiiuk, freestocks, Jakub Klucky, J Williams, Adam Jaime, Andrew Neel, Lindsay Cash, Bianka Csenki, NorthLeg Official, Nate Johnston, Jessica Ruscello, Emmy Smith, Joshua Soliz, Allan Lainez, Eduardo Cano Photo Co.
