#!/usr/bin/env python3
"""NT Griausmas: prekybos centrų sluoksnio duomenų generatorius.

Traukia parduotuves ir prekybos centrus iš OpenStreetMap (Overpass API),
Vilniaus miesto savivaldybės ribą – iš Nominatim (OSM administracinė riba,
relation 968952), priskiria tinklą, formatą ir aprėpties klasę pagal
prekybos-centru-sluoksnis.md ir įrašo data/prekybos-centrai.json.

Teritorija: savivaldybė (su Grigiškėmis) + ~3 km buferis už ribos.
Buferio taškai žymimi zona="buferis" (žemėlapyje rodomi prislopintai).

Rankinės pataisos ir formato žodynas – MANUAL žodynas žemiau, raktas
"<tipas>/<osm_id>". Regeneruojant pataisos nedingsta. Naują pataisą
dėti ten, ne tiesiai į JSON.

Paleidimas:  python3 prekybos_centrai.py   (iš ~/workspace/nt-griausmas/)
Tik stdlib. Viena Overpass + viena Nominatim užklausa, User-Agent su
NT-Griausmas (fair-use). Duomenys: © OpenStreetMap contributors, ODbL.
"""

import json
import math
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

UA = "NT-Griausmas/1.0 (prekybos-centru sluoksnis; https://nt.griausmas.lt)"
PATIKRINIMO_DATA = "2026-12-27"
BUFERIS_M = 3000
OUT = Path(__file__).resolve().parent / "data" / "prekybos-centrai.json"

TINKLAI = {
    "maxima": {"pavadinimas": "Maxima", "spalva": "#0057a8"},
    "iki": {"pavadinimas": "IKI", "spalva": "#e2001a"},
    "rimi": {"pavadinimas": "Rimi", "spalva": "#d22630"},
    "lidl": {"pavadinimas": "Lidl", "spalva": "#0050aa"},
    "norfa": {"pavadinimas": "Norfa", "spalva": "#f39200"},
    "aibe": {"pavadinimas": "Aibė", "spalva": "#6a9a2a"},
    "express-market": {"pavadinimas": "Express Market", "spalva": "#8e44ad"},
    "mere": {"pavadinimas": "Mere", "spalva": "#b8860b"},
    "prekybos-centras": {"pavadinimas": "Prekybos centrai", "spalva": "#14213d"},
}

KLASES = {
    "patogumo": 600,
    "vietine": 800,
    "supermarketas": 1500,
    "diskontas": 1800,
    "didelis_supermarketas": 2500,
    "hipermarketas": 3500,
    "regioninis": 5000,
    "prekybos_centras": 3000,
}

# ---------------------------------------------------------------------------
# Rankinis žodynas: formato konfliktai, OSM trūkumai, pastabos.
# Raktas "<tipas>/<osm_id>", reikšmė – perrašomi laukai.
# ---------------------------------------------------------------------------
MANUAL = {
    # Maxima Medeinos g. 39: name "Maxima X", brand "Maxima XXX".
    # Katalogai (info.lt, geltoni.lt) ir maxima.lt sąrašas – X.
    "node/2371611209": {
        "formatas": "X",
        "pastaba": "OSM konfliktas: name „Maxima X“, brand „Maxima XXX“; "
                   "pagal katalogus (info.lt) – X, brand klaidingas.",
    },
    # Maxima Laisvės pr. 26: name "Maxima X", brand "Maxima XX".
    # Katalogai (info.lt, geltoni.lt) – XX.
    "way/517727277": {
        "formatas": "XX",
        "pavadinimas": "Maxima XX",
        "pastaba": "OSM konfliktas: name „Maxima X“, brand „Maxima XX“; "
                   "pagal katalogus (info.lt) – XX, name klaidingas.",
    },
    # Maxima Pergalės g. 40 (Naujoji Vilnia): OSM formato nenurodo.
    # maxima.lt 2026-01-27: „dviejų X“ parduotuvė.
    "way/710485999": {
        "formatas": "XX",
        "pavadinimas": "Maxima XX",
        "pastaba": "OSM formato nenurodo; maxima.lt (2026-01-27) – dviejų X (XX).",
    },
    # Maxima be adreso/formato OSM, koordinatės = Parko g. 60A.
    # maxima.lt 2026-01-27: Parko g. 23 ir 60A – vieno X parduotuvės.
    "node/2853348543": {
        "formatas": "X",
        "pavadinimas": "Maxima X",
        "adresas": "Parko g. 60A",
        "pastaba": "OSM be adreso ir formato; koordinatės atitinka Parko g. 60A, "
                   "maxima.lt (2026-01-27) – vieno X.",
    },
    # Maxima be adreso/formato OSM, koordinatės = Mokslininkų g. 9A (Bajorai).
    # maxima.lt 2019-03-28: X formato parduotuvė Mokslininkų g. 9A.
    "node/6370371204": {
        "formatas": "X",
        "pavadinimas": "Maxima X",
        "adresas": "Mokslininkų g. 9A",
        "pastaba": "OSM be adreso ir formato; koordinatės atitinka Mokslininkų g. 9A, "
                   "maxima.lt (2019-03-28) – X formatas.",
    },
    # Maxima XX Viršuliškių g. 30 OSM pažymėta shop=mall – tai parduotuvė.
    "way/60494716": {
        "pastaba": "OSM shop=mall, bet tai Maxima XX parduotuvė, ne prekybos centras.",
    },
    # Norfa be formato žymės, realiai Hyper (prekybos-centru-sluoksnis.md §2).
    "way/96867878": {
        "formatas": "Hyper",
        "pavadinimas": "Norfa Hyper",
        "pastaba": "OSM formato nenurodo; realiai Norfa Hyper (rankinis žodynas).",
    },
    "way/140987269": {
        "formatas": "Hyper",
        "pavadinimas": "Norfa Hyper (bazė)",
        "pastaba": "OSM „Norfa bazė“ be formato; realiai Norfa Hyper (rankinis žodynas).",
    },
    # Aibė: du OSM taškai su tuo pačiu adresu Giedraičių g. 85, ~770 m atstumu.
    "node/14320724438": {
        "pastaba": "Adresas Giedraičių g. 85 dubliuojasi su kitu Aibė tašku "
                   "(node/996950975), koordinatės skiriasi ~770 m – vienas įrašas "
                   "greičiausiai klaidingas, patikrinti vietoje/OSM.",
    },
    # IKI Express 24/7 Didžioji g. 6 – buvusi autonominė IKI GO!,
    # projektas užbaigtas 2025-10-01 (prekybos-centru-sluoksnis.md §2).
    "node/10098197259": {
        "pastaba": "Buvusi autonominė IKI GO!; tinklas projektą užbaigė 2025-10-01 – "
                   "įrašas gali būti pasenęs.",
    },
}

# Sąmoningai praleidžiami OSM objektai (su priežastimi ataskaitai).
PRALEISTI = {
    # shop=mall be pavadinimo Estų g. 1 – ten IKI (node/12303929978),
    # atskiro prekybos centro pavadinimo nėra.
    "way/1259594121": "shop=mall be pavadinimo, Estų g. 1",
}


def http_json(url, data=None):
    req = urllib.request.Request(
        url,
        data=urllib.parse.urlencode(data).encode() if data else None,
        headers={"User-Agent": UA},
    )
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read().decode("utf-8"))


def gauti_riba():
    """Savivaldybės poligonas iš Nominatim. Grąžina (žiedai, bbox)."""
    q = urllib.parse.urlencode({
        "q": "Vilniaus miesto savivaldybė",
        "format": "jsonv2",
        "polygon_geojson": 1,
        "limit": 1,
    })
    res = http_json(f"https://nominatim.openstreetmap.org/search?{q}")
    if not res or "geojson" not in res[0]:
        sys.exit("Nominatim negrąžino savivaldybės poligono")
    geo = res[0]["geojson"]
    if geo["type"] == "Polygon":
        poligonai = [geo["coordinates"]]
    elif geo["type"] == "MultiPolygon":
        poligonai = geo["coordinates"]
    else:
        sys.exit(f"N netikėtas ribos tipas: {geo['type']}")
    # bbox: [min_lat, max_lat, min_lng, max_lng]
    bbox = [float(x) for x in res[0]["boundingbox"]]
    return poligonai, bbox


def gauti_osm(bbox):
    """Viena Overpass užklausa: parduotuvės išplėstoje ribos dėžėje."""
    s, n, w, e = bbox[0] - 0.045, bbox[1] + 0.045, bbox[2] - 0.075, bbox[3] + 0.075
    query = f"""[out:json][timeout:120];
(
  nwr["shop"~"^(supermarket|convenience|department_store|mall|wholesale|hypermarket|general)$"]({s},{w},{n},{e});
);
out center tags;"""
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


# --- geometrija (be shapely): taškas poligone + atstumas iki ribos ---------

def _ziede(lat, lng, ring):
    viduje = False
    for i in range(len(ring)):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % len(ring)]
        if (y1 > lat) != (y2 > lat):
            if lng < x1 + (lat - y1) * (x2 - x1) / (y2 - y1):
                viduje = not viduje
    return viduje


def viduje(lat, lng, poligonai):
    for poly in poligonai:
        if _ziede(lat, lng, poly[0]) and not any(
                _ziede(lat, lng, hole) for hole in poly[1:]):
            return True
    return False


def atstumas_iki_ribos_m(lat, lng, poligonai):
    kx = 111320 * math.cos(math.radians(lat))
    ky = 110540
    px, py = lng * kx, lat * ky
    best = math.inf
    for poly in poligonai:
        for ring in poly:
            for i in range(len(ring) - 1):
                ax, ay = ring[i][0] * kx, ring[i][1] * ky
                bx, by = ring[i + 1][0] * kx, ring[i + 1][1] * ky
                dx, dy = bx - ax, by - ay
                l2 = dx * dx + dy * dy
                t = 0 if l2 == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / l2))
                best = min(best, math.hypot(px - (ax + t * dx), py - (ay + t * dy)))
    return best


# --- tinklo / formato / klasės priskyrimas ---------------------------------

def tinklas(tags):
    s = " ".join(str(tags.get(k, "")) for k in ("name", "brand", "operator", "type")).lower()
    if tags.get("shop") == "mall" and not re.search(r"\bmaxima\b", s):
        return "prekybos-centras"
    if re.search(r"\bmaxima\b", s):
        return "maxima"
    if "express market" in s:
        return "express-market"
    if re.search(r"\biki\b", s) or "palink" in s:
        return "iki"
    if re.search(r"\brimi\b", s):
        return "rimi"
    if re.search(r"\blidl\b", s):
        return "lidl"
    if re.search(r"\bnorfa\b", s):
        return "norfa"
    if re.search(r"aib[ėe]", s):
        return "aibe"
    if re.search(r"\bmere\b", s):
        return "mere"
    return None  # Circle K, Viada, Promo, Čia, smulkios be tinklo – neįtraukiami


def formatas_klase(tk, tags):
    """Grąžina (formatas, klase, spindulys_m_perrasymas, pastaba)."""
    name = tags.get("name") or ""
    brand = tags.get("brand") or ""
    typ = tags.get("type") or ""
    shop = tags.get("shop") or ""
    low = f"{name} {brand}".lower()

    if tk == "maxima":
        fmt = None
        for src in (name, brand):  # name pirmiau; konfliktus taiso MANUAL
            m = re.search(r"maxima\s+(xxxx|xxx|xx|x)\b", src.lower())
            if m:
                fmt = m.group(1).upper()
                break
        klase = {"X": "vietine", "XX": "supermarketas", "XXX": "hipermarketas",
                 "XXXX": "regioninis"}.get(fmt, "vietine")
        pastaba = None if fmt else "OSM formato nenurodo; klasė numanoma (vietinė)."
        return fmt, klase, None, pastaba

    if tk == "iki":
        if "express" in low or "express" in typ.lower():
            return "Express", "patogumo", None, None
        if "didžiosios" in typ.lower():
            return "Didžiosios", "supermarketas", None, None
        if "cento" in typ.lower() or "cento" in low:
            return "Cento", "supermarketas", None, None
        if shop == "convenience":
            return None, "vietine", None, \
                "OSM shop=convenience, formato žymės nėra; klasė – vietinė."
        return None, "supermarketas", None, None

    if tk == "rimi":
        if "hyper" in low:
            return "Hyper", "hipermarketas", None, None
        if "express" in low or "mini" in low:
            return "Express", "patogumo", None, None
        if shop == "convenience":
            return "Express (numanoma)", "patogumo", None, \
                "OSM shop=convenience be formato žymės; numanoma Express/Mini."
        return "Super (numanoma)", "supermarketas", None, \
            "OSM formato nenurodo; numanoma Rimi Super."

    if tk == "norfa":
        m = re.search(r"norfa\s+(xxl|xl|hyper|h|s|l)\b", low)
        fmt = m.group(1).upper() if m else None
        if fmt == "HYPER":
            fmt = "Hyper"
        klase = {"S": "patogumo", "L": "patogumo", "XL": "supermarketas",
                 "XXL": "didelis_supermarketas", "H": "hipermarketas",
                 "Hyper": "hipermarketas"}.get(fmt, "supermarketas")
        pastaba = None if fmt else "OSM formato nenurodo; klasė numanoma (supermarketas)."
        return fmt, klase, None, pastaba

    if tk == "lidl":
        return None, "diskontas", None, None
    if tk == "mere":
        # Mere mažesnis už Lidl: klasė diskontas, spindulys perrašytas į 1200 m.
        return None, "diskontas", 1200, None
    if tk in ("aibe", "express-market"):
        return None, "patogumo", None, None
    if tk == "prekybos-centras":
        return None, "prekybos_centras", None, None
    raise ValueError(tk)


def slugify(text):
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.lower().replace("„", "").replace("“", "").replace('"', "")
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def pavadinimas(tk, tags, fmt):
    name = (tags.get("name") or "").strip()
    if not name:
        return TINKLAI[tk]["pavadinimas"]
    name = re.sub(r"^Iki\b", "IKI", name)
    name = re.sub(r"\bRIMI\b", "Rimi", name)
    name = re.sub(r"^Hyper Rimi\b", "Rimi Hyper", name)
    name = re.sub(r"^Express market$", "Express Market", name)
    if tk == "maxima" and fmt and re.fullmatch(r"Maxima( bazė)?", name):
        name = f"Maxima {fmt}" + (" (bazė)" if "bazė" in name else "")
    return name


def adresas(tags):
    street, nr = tags.get("addr:street"), tags.get("addr:housenumber")
    if not street:
        return None
    addr = f"{street} {nr}" if nr else street
    city = tags.get("addr:city")
    if city and city != "Vilnius":
        addr += f", {city}"
    return addr


def main():
    poligonai, bbox = gauti_riba()
    elements = gauti_osm(bbox)

    centrai, praleista = [], []
    for el in elements:
        tags = el.get("tags", {})
        tk = tinklas(tags)
        if not tk:
            continue
        key = f"{el['type']}/{el['id']}"
        if key in PRALEISTI:
            praleista.append((key, PRALEISTI[key]))
            continue
        if tk == "prekybos-centras" and not (tags.get("name") or "").strip():
            praleista.append((key, "shop=mall be pavadinimo"))
            continue
        if el["type"] == "node":
            lat, lng = el["lat"], el["lon"]
        else:
            lat, lng = el["center"]["lat"], el["center"]["lon"]
        if viduje(lat, lng, poligonai):
            zona = "savivaldybe"
        elif atstumas_iki_ribos_m(lat, lng, poligonai) <= BUFERIS_M:
            zona = "buferis"
        else:
            continue

        fmt, klase, spindulys, pastaba = formatas_klase(tk, tags)
        entry = {
            "id": None,  # slug žemiau, kai žinomas galutinis pavadinimas/adresas
            "tinklas": tk,
            "pavadinimas": pavadinimas(tk, tags, fmt),
            "formatas": fmt,
            "klase": klase,
            "adresas": adresas(tags),
            "koordinates": [round(lat, 6), round(lng, 6)],
            "spindulys_m": spindulys,
            "busena": "veikia",
            "zona": zona,
            "saltinis": "OpenStreetMap",
            "saltinio_url": f"https://www.openstreetmap.org/{key}",
            "patikrinimo_data": PATIKRINIMO_DATA,
            "pastaba": pastaba,
            "_osm": key,
        }
        # Rankinis žodynas perrašo automatiškai nustatytus laukus.
        for field, value in MANUAL.get(key, {}).items():
            entry[field] = value
        if tk == "norfa" and entry["formatas"] == "Hyper":
            entry["klase"] = "hipermarketas"
        if tk == "maxima" and entry["formatas"]:
            entry["klase"] = {"X": "vietine", "XX": "supermarketas",
                              "XXX": "hipermarketas", "XXXX": "regioninis"}[entry["formatas"]]
        centrai.append(entry)

    # Stabilūs, skaitomi slug'ai; susidūrus pridedamas OSM id.
    centrai.sort(key=lambda c: (list(TINKLAI).index(c["tinklas"]),
                                c["zona"] != "savivaldybe",
                                c["pavadinimas"], c["adresas"] or "", c["_osm"]))
    used = set()
    for c in centrai:
        base = slugify(c["pavadinimas"] + ("-" + c["adresas"] if c["adresas"] else ""))
        if not c["adresas"]:
            base += "-osm" + c["_osm"].split("/")[1]
        c["id"] = base if base not in used else f"{base}-osm{c['_osm'].split('/')[1]}"
        used.add(c["id"])
        del c["_osm"]

    # Validacija
    assert len({c["id"] for c in centrai}) == len(centrai), "id nesikalba"
    for c in centrai:
        lat, lng = c["koordinates"]
        assert 54.4 < lat < 55.0 and 24.8 < lng < 25.7, c
        assert c["klase"] in KLASES and c["tinklas"] in TINKLAI, c
        assert c["zona"] in ("savivaldybe", "buferis"), c

    data = {
        "_pastaba": "Veikiantys prekybos centrai ir maisto parduotuvės Vilniaus miesto "
                    "savivaldybėje (su Grigiškėmis) ir ~3 km buferyje už ribos "
                    "(zona=buferis, žemėlapyje prislopinti). Formatas pagal OSM "
                    "name/brand/type + rankinį žodyną prekybos_centrai.py; aprėpties "
                    "spindulys pagal klasę (klases), jei spindulys_m nenurodytas "
                    "atskirai. Šaltinis: OpenStreetMap (ODbL) + rankinės pataisos. "
                    "Neįtraukti: degalinių parduotuvės (Circle K, Viada), Promo "
                    "Cash&Carry, Čia ir smulkios parduotuvės be tinklo.",
        "tinklai": TINKLAI,
        "klases": KLASES,
        "centrai": centrai,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    print(f"Įrašyta {OUT}: {len(centrai)} centrų")
    for zona in ("savivaldybe", "buferis"):
        cnt = Counter(c["tinklas"] for c in centrai if c["zona"] == zona)
        print(zona, sum(cnt.values()), dict(cnt))
    fmt = Counter(c["formatas"] for c in centrai
                  if c["tinklas"] == "maxima" and c["zona"] == "savivaldybe")
    print("Maxima formatai savivaldybėje:", dict(fmt))
    kl = Counter((c["zona"], c["klase"]) for c in centrai)
    for zona in ("savivaldybe", "buferis"):
        print(zona, {k: v for (z, k), v in sorted(kl.items()) if z == zona})
    for key, why in praleista:
        print("PRALEISTA:", key, why)


if __name__ == "__main__":
    main()
