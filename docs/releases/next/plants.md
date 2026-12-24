kind: feature

**Plants: scan one, and SirisOS reminds you when to water it.**

- **Scan a plant** with the camera (or choose a photo). SirisAI works out what it is and fills in its name, kind, how thirsty it is, the light it likes and a tip. It's a guess: check it, or tap one of the other plants it could be.
- **Inside or outside?** You're asked for each one, and it changes the watering a lot.
- **A cycle is recommended for each plant,** from how thirsty it is, where it is and the season, so it stretches out in winter by itself. Use your own number of days instead whenever you like.
- **One reminder a day,** at 8am unless you change it, naming each plant that's due. "Watered" and "Soil's still damp" (asks again in two days) are on the notification. It waits until you're home.
- **Outside, the weather counts.** 5 mm of rain is a watering, a plant that's due waits when rain's coming, and a day of 30° or more brings one due tomorrow forward. For a plant under cover, turn off "Rain reaches it".
- **On Home,** "Water the plants" shows only on days something needs it. The page is under Household.
- The Garden card is unchanged: it's for watering the whole garden, plants are one by one.
- Scanning needs the SirisAI update that came with this. Without it you can still add plants by name.

![Scanning a plant](images/plants-scan.jpg)

![What needs water today](images/plants-water-today.jpg)

**For the record**

- `app/plants/` (`service.py` has the cycles and the weather rules, `species.py` how thirsty about 180 common plant names are, which goes over the photo's guess), `GET /api/v1/plants` and the routes in `api.py`. Kept in `plants.json`, photos in `plant-photos/`, both in the nightly backup; changes can be undone.
- SirisAI's `POST /siris/plants/identify` reads the photo with the vision model on your server. The photo is shrunk first, which also drops where and when it was taken.
- Tests: `tests/test_plants.py` and `Plants.test.tsx`.
