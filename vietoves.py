#!/usr/bin/env python3
"""NT Griausmas: vietovių pavadinimų generatorius „white spots“ reitingui.

Traukia vietovių taškus iš OpenStreetMap (Overpass API):
node["place"~"^(suburb|neighbourhood|village|hamlet|town)$"]["name"]
dėžėje (54.55, 25.05, 54.85, 25.45) – Vilnius su pakraščiais ir
Grigiškėmis; name="Vilnius" išmetamas. Įrašo data/vietoves.json.

Be OSM taškų faile yra INKARINES vietovės: 10 teritorijų iš
2026-12-27 „white spots“ reitingo (visi tinklai be prekybos centrų,
pirminė zona). Jų pavadinimai ir seniūnijos – iš to reitingo,
koordinatės – gyventojais svertiniai fragmentų centroidai, skaičiuoti
iš gyvenamosios maskės (data/gyvenamoji-maske.json). Žemėlapyje
teritorija pirmiausia pavadinama pagal artimiausią inkarinę vietovę
(≤1,5 km), kitaip – pagal artimiausią OSM vietovės tašką (≤2 km),
kitaip – „Teritorija N“. Pavadinimai nesugalvojami: tik šie du šaltiniai.

Paleidimas:  python3 vietoves.py   (iš ~/workspace/nt-griausmas/)
Tik stdlib. Viena Overpass užklausa su atsarginiu serveriu,
User-Agent su NT-Griausmas (fair-use). Duomenys: © OpenStreetMap
contributors, ODbL.
"""

import json
import sys
import urllib.parse
import urllib.request
from collections import Counter
from datetime import date
from pathlib import Path

UA = "NT-Griausmas/1.0 (prekybos-centru sluoksnis; https://nt.griausmas.lt)"
OUT = Path(__file__).resolve().parent / "data" / "vietoves.json"
# bbox: pietūs, vakarai, šiaurė, rytai
BBOX = (54.55, 25.05, 54.85, 25.45)

# Inkarinės vietovės iš 2026-12-27 „white spots“ reitingo: pavadinimas,
# seniūnija ir gyventojais svertinis fragmento centroidas iš maskės.
# Regeneruojant OSM taškus šios eilutės nedingsta – jos čia, ne JSON.
INKARINES = [
    {"pavadinimas": "Kryžiokų sodai", "seniunija": "Verkiai",
     "koordinates": [54.78283, 25.36521]},
    {"pavadinimas": "Pupojai", "seniunija": "Antakalnis",
     "koordinates": [54.71351, 25.37614]},
    {"pavadinimas": "Sakališkės", "seniunija": "Verkiai",
     "koordinates": [54.80971, 25.32476]},
    {"pavadinimas": "Pagirių pakraštys", "seniunija": "Paneriai",
     "koordinates": [54.58412, 25.16739]},
    {"pavadinimas": "Antaviliai", "seniunija": "Antakalnis",
     "koordinates": [54.79450, 25.39723]},
    {"pavadinimas": "Popieriaus g. apylinkės", "seniunija": "Verkiai",
     "koordinates": [54.76186, 25.33577]},
    {"pavadinimas": "Vismaliukai", "seniunija": "Antakalnis",
     "koordinates": [54.75248, 25.42695]},
    {"pavadinimas": "Eglinės sodai", "seniunija": "Naujoji Vilnia",
     "koordinates": [54.70392, 25.44934]},
    {"pavadinimas": "Kiaunių g. apylinkės", "seniunija": "Paneriai",
     "koordinates": [54.59421, 25.17363]},
    {"pavadinimas": "Bičiulių g. apylinkės", "seniunija": "Paneriai",
     "koordinates": [54.60291, 25.13894]},
]


def http_json(url, data=None):
    req = urllib.request.Request(
        url,
        data=urllib.parse.urlencode(data).encode() if data else None,
        headers={"User-Agent": UA},
    )
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read().decode("utf-8"))


def gauti_osm():
    """Viena Overpass užklausa: vietovių taškai dėžėje BBOX."""
    s, w, n, e = BBOX
    query = f"""[out:json][timeout:120];
(
  node["place"~"^(suburb|neighbourhood|village|hamlet|town)$"]["name"]({s},{w},{n},{e});
);
out body;"""
    last = None
    for url in ("https://overpass-api.de/api/interpreter",
                "https://overpass.kumi.systems/api/interpreter"):
        try:
            data = http_json(url, {"data": query})
            print(f"Overpass: {url} OK, OSM bazė "
                  f"{data.get('osm3s', {}).get('timestamp_osm_base')}, "
                  f"{len(data['elements'])} objektų dėžėje")
            return data["elements"]
        except Exception as exc:  # noqa: BLE001 – bandom kitą veidrodį
            print(f"Overpass {url} nepavyko: {exc}")
            last = exc
    sys.exit(f"Overpass nepasiekiamas: {last}")


def main():
    elements = gauti_osm()

    vietoves, praleista = [], 0
    for el in elements:
        tags = el.get("tags", {})
        pavadinimas = (tags.get("name") or "").strip()
        if not pavadinimas or pavadinimas == "Vilnius":
            praleista += 1
            continue
        vietoves.append({
            "pavadinimas": pavadinimas,
            "tipas": tags.get("place"),
            "koordinates": [round(el["lat"], 6), round(el["lon"], 6)],
            "osm_id": el["id"],
        })

    # Stabilus rūšiavimas; dublikatų (tas pats pavadinimas keliose
    # vietose) neišmetame – žemėlapis renkasi artimiausią tašką.
    vietoves.sort(key=lambda v: (v["pavadinimas"], v["koordinates"]))

    # Validacija
    assert INKARINES and all(
        BBOX[0] <= v["koordinates"][0] <= BBOX[2]
        and BBOX[1] <= v["koordinates"][1] <= BBOX[3]
        for v in vietoves + INKARINES), "koordinatės už dėžės ribų"
    assert all(v["pavadinimas"] != "Vilnius" for v in vietoves)

    data = {
        "_pastaba": "Vietovių pavadinimai „white spots“ teritorijų "
                    "reitingui pavadinti. „vietoves“ – OpenStreetMap "
                    "place taškai (suburb/neighbourhood/village/hamlet/"
                    "town su name) dėžėje (54.55, 25.05, 54.85, 25.45), "
                    "name=„Vilnius“ išmestas. „inkarines“ – 10 "
                    "teritorijų iš 2026-12-27 „white spots“ reitingo: "
                    "pavadinimai ir seniūnijos iš to reitingo, "
                    "koordinatės – gyventojais svertiniai fragmentų "
                    "centroidai, skaičiuoti iš gyvenamosios maskės. "
                    "Šaltinis: OpenStreetMap (ODbL); generuoja "
                    "vietoves.py.",
        "saltinis": "OpenStreetMap (ODbL), place taškai per Overpass; "
                    "inkarinės vietovės – 2026-12-27 reitingas, "
                    "centroidai iš gyvenamosios maskės",
        "sugeneruota": date.today().isoformat(),
        "inkarines": INKARINES,
        "vietoves": vietoves,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n",
                   encoding="utf-8")

    print(f"Įrašyta {OUT}: {len(vietoves)} OSM vietovių, "
          f"{len(INKARINES)} inkarinių, praleista {praleista}")
    print("Tipai:", dict(Counter(v["tipas"] for v in vietoves)))


if __name__ == "__main__":
    main()
