#!/usr/bin/env python3
"""NT Griausmas: gyvenamoji maskė white spots skaičiavimui (100x100 m tinklelis).

Šaltinis – Vilniaus miesto savivaldybės GIS (gis.vplanas.lt), servisas
Interaktyvus_zemelapis2/Planavimas_ir_statyba_VMSA/MapServer:
  sluoksnis 211 – „Gyventojų skaičius 1 ha pagal deklaruotą gyvenamąją vietą“
                  (100x100 m = 1 ha celės; gretimos vienodos reikšmės celės
                  sluoksnyje sulietos į didesnius poligonus, čia išskaidomos
                  atgal į 100 m tinklelį; reikšmė „<11“ – cenzūruota, t. y.
                  1–10 gyventojų celei, tikslaus skaičiaus sluoksnis neduoda;
                  reikšmė None – fonas / be gyventojų, neimama);
  sluoksnis 22  – BP 2021 funkcinės zonos (maskei cenzūruotoms celėms).

Maskės taisyklė (žr. prekybos-centru-sluoksnis.md, 3 skyrius):
  * celė su žinomu skaičiumi (>=11 gyv./ha, t. y. >1 000 gyv./km²) įtraukiama
    visada – tankis pats įrodo apgyvendintumą, BP zonai čia nereikia, nes BP
    poligonai smulkūs (gatvės, želdynai tarp namų) ir centroido testas
    išmestų apie trečdalį gyventojų;
  * cenzūruota celė („<11“, galimas tankis 100–1 000 gyv./km²) įtraukiama tik
    jei >=10 % celės ploto dengia BP gyvenamoji / centrų (mišri) / paslaugų
    (komercinė) zona, ir jai priskiriamas įvertis 4,5 gyv. (tikrasis vidurkis
    tokiose celėse nežinomas; pagal žinomų reikšmių pasiskirstymą tikėtina
    apie 4–5). Taip miškai, sodai ir pramonė į maskę nepatenka.
Slenkstis atitinka metodikos >~500 gyv./km² (>5 gyv. 100 m celei) tiek, kiek
leidžia cenzūruoti šaltinio duomenys.

Dėmesio: deklaruota gyvenamoji vieta < faktinis gyventojų skaičius (dalis
vilniečių deklaruoti kitur), o sluoksnio duomenų data servise nenurodyta –
suma bus mažesnė už oficialų savivaldybės gyventojų skaičių (~600 tūkst.).

Rezultatas: data/gyvenamoji-maske.json
  {"_pastaba": ..., "saltinis": ..., "sugeneruota": "YYYY-MM-DD",
   "cele_m": 100, "celes": [[lat, lng, gyventojai], ...]}
Paleidžiama iš ~/workspace/nt-griausmas/:  python3 maske.py
"""
import collections
import datetime as dt
import json
import math
import time
import urllib.parse
import urllib.request
from pathlib import Path

BASE = ("https://gis.vplanas.lt/arcgis/rest/services/Interaktyvus_zemelapis2/"
        "Planavimas_ir_statyba_VMSA/MapServer")
SL_GYVENTOJAI = 211
SL_BP = 22
# BP zonos, laikomos gyvenamąja / mišria / komercine (FUNKC_ZON kodai):
BP_ZONOS = {"U_GG_E_F", "U_GG_M_F", "U_GG_V_F", "U_GG_I_F",  # gyvenamoji
            "U_GC_P_F", "U_GC_R_F",                          # centrų (mišri)
            "U_KD_F"}                                        # paslaugų
BP_MIN_DALIS = 0.10        # min. BP zonų dalis cenzūruotos celės plote
CENZ_IVERTIS = 4.5         # įvertis „<11“ celei
CELE = 100.0               # celės kraštinė, m (1 ha)
# Tinklelio ribų poslinkis LKS94: ribos ties ...86,78195489 + 100*k
TINKLELIO_X0 = 86.78195489
TINKLELIO_Y0 = 40.78195489

REZULTATAS = Path(__file__).parent / "data" / "gyvenamoji-maske.json"


def gauti(sluoksnis, laukai, papildomi=None):
    """Visos eilutės iš sluoksnio su geometrija (LKS94), puslapiuojant po 2000."""
    visi, nuo = [], 0
    while True:
        p = dict(where="1=1", outFields=laukai, f="json",
                 orderByFields="OBJECTID", resultOffset=nuo,
                 resultRecordCount=2000, returnGeometry="true")
        if papildomi:
            p.update(papildomi)
        q = urllib.parse.urlencode(p)
        req = urllib.request.Request(f"{BASE}/{sluoksnis}/query?{q}",
                                     headers={"User-Agent": "NT-Griausmas/1.0"})
        with urllib.request.urlopen(req, timeout=180) as r:
            d = json.load(r)
        if "features" not in d:
            raise RuntimeError(f"Sluoksnis {sluoksnis}: {str(d)[:300]}")
        visi += d["features"]
        if len(d["features"]) < 2000:
            return visi
        nuo += 2000
        time.sleep(0.3)


def poligono_plotas(rings):
    """Plotas m² (ArcGIS žiedai: išoriniai ir skylės priešingų krypčių)."""
    suma = 0.0
    for ring in rings:
        a = 0.0
        for i in range(len(ring) - 1):
            a += ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1]
        suma += a / 2
    return abs(suma)


def taskas_poligone(x, y, rings):
    viduje = False
    for ring in rings:
        j = len(ring) - 1
        for i in range(len(ring)):
            xi, yi = ring[i]
            xj, yj = ring[j]
            if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
                viduje = not viduje
            j = i
    return viduje


def isskaidyti_i_celes(features):
    """Sulietus 1 ha poligonus išskaido į 100 m celes: [(cx, cy, reikšmė)]."""
    celes = []
    for f in features:
        v = f["attributes"]["gyv_sk_1ha"]
        if v is None:            # fonas / be gyventojų
            continue
        rings = f["geometry"]["rings"]
        xs = [p[0] for r in rings for p in r]
        ys = [p[1] for r in rings for p in r]
        # pirmas centroidas, kurio koordinatė tinklelio žingsnyje
        kx = math.ceil((min(xs) - TINKLELIO_X0) / CELE - 0.5)
        ky = math.ceil((min(ys) - TINKLELIO_Y0) / CELE - 0.5)
        rasta = 0
        x = TINKLELIO_X0 + (kx + 0.5) * CELE
        while x < max(xs):
            y = TINKLELIO_Y0 + (ky + 0.5) * CELE
            while y < max(ys):
                if taskas_poligone(x, y, rings):
                    celes.append((x, y, v.strip()))
                    rasta += 1
                y += CELE
            x += CELE
        tiketa = round(poligono_plotas(rings) / (CELE * CELE))
        if rasta != tiketa:
            raise RuntimeError(
                f"OBJECTID {f['attributes']['OBJECTID']}: plotas {tiketa} ha, "
                f"bet rasta {rasta} celių – tinklelis nesutampa su šaltiniu")
    return celes


def kirpto_plota(ring, x0, y0, x1, y1):
    """Žiedo dalis celės kvadrate (Sutherland–Hodgman), plotas m²."""
    poly = ring[:-1] if len(ring) > 1 and ring[0] == ring[-1] else list(ring)
    ribos = ((0, x0, 1), (0, x1, -1), (1, y0, 1), (1, y1, -1))  # ašis, riba, ženklas
    for asis, riba, zenklas in ribos:
        if not poly:
            return 0.0
        naujas = []
        for i in range(len(poly)):
            c, p = poly[i], poly[i - 1]
            ci = zenklas * (c[asis] - riba) >= 0
            pi = zenklas * (p[asis] - riba) >= 0
            if ci != pi:
                t = (riba - p[asis]) / (c[asis] - p[asis])
                naujas.append((p[0] + t * (c[0] - p[0]),
                               p[1] + t * (c[1] - p[1])))
            if ci:
                naujas.append(c)
        poly = naujas
    a = 0.0
    for i in range(len(poly)):
        x, y = poly[i]
        x2, y2 = poly[(i + 1) % len(poly)]
        a += x * y2 - x2 * y
    return abs(a) / 2


class BpZonos:
    """BP gyvenamųjų/mišrių/komercinių zonų dalis celės plote."""

    def __init__(self, features):
        self.poligonai = []      # (rings, bbox)
        self.kibirai = collections.defaultdict(list)
        for f in features:
            if (f["attributes"]["FUNKC_ZON"] or "").strip() not in BP_ZONOS:
                continue
            rings = f["geometry"]["rings"]
            xs = [p[0] for r in rings for p in r]
            ys = [p[1] for r in rings for p in r]
            bbox = (min(xs), min(ys), max(xs), max(ys))
            idx = len(self.poligonai)
            self.poligonai.append((rings, bbox))
            for bx in range(int(bbox[0] // 500), int(bbox[2] // 500) + 1):
                for by in range(int(bbox[1] // 500), int(bbox[3] // 500) + 1):
                    self.kibirai[(bx, by)].append(idx)

    def dalis(self, cx, cy):
        x0, x1, y0, y1 = cx - 50, cx + 50, cy - 50, cy + 50
        kandidatai = set()
        for bx in range(int(x0 // 500), int(x1 // 500) + 1):
            for by in range(int(y0 // 500), int(y1 // 500) + 1):
                kandidatai.update(self.kibirai.get((bx, by), ()))
        plotas = 0.0
        for idx in kandidatai:
            rings, bbox = self.poligonai[idx]
            if bbox[2] < x0 or bbox[0] > x1 or bbox[3] < y0 or bbox[1] > y1:
                continue
            # Skylės žiedai čia pridedami, ne atimami – dalis gali kiek
            # viršyti tikrąją; slenksčiui 10 % tai nereikšminga.
            for ring in rings:
                plotas += kirpto_plota(ring, x0, y0, x1, y1)
        return plotas / (CELE * CELE)


def lks_i_wgs(x, y):
    """LKS94 (EPSG:3346) -> WGS84. Patikrinta prieš serverio outSR=4326."""
    a = 6378137.0
    f = 1 / 298.257222101
    k0 = 0.9998
    lon0 = math.radians(24)
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)
    mu = (y / k0) / (a * (1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256))
    e1 = (1 - math.sqrt(1 - e2)) / (1 + math.sqrt(1 - e2))
    fp = (mu + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * math.sin(2 * mu)
          + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32) * math.sin(4 * mu)
          + (151 * e1 ** 3 / 96) * math.sin(6 * mu)
          + (1097 * e1 ** 4 / 512) * math.sin(8 * mu))
    sinf, cosf, tanf = math.sin(fp), math.cos(fp), math.tan(fp)
    c1 = ep2 * cosf ** 2
    t1 = tanf ** 2
    n1 = a / math.sqrt(1 - e2 * sinf ** 2)
    r1 = a * (1 - e2) / (1 - e2 * sinf ** 2) ** 1.5
    d = (x - 500000) / (n1 * k0)
    lat = fp - (n1 * tanf / r1) * (
        d ** 2 / 2
        - (5 + 3 * t1 + 10 * c1 - 4 * c1 ** 2 - 9 * ep2) * d ** 4 / 24
        + (61 + 90 * t1 + 298 * c1 + 45 * t1 ** 2 - 252 * ep2 - 3 * c1 ** 2)
        * d ** 6 / 720)
    lon = lon0 + (d - (1 + 2 * t1 + c1) * d ** 3 / 6
                  + (5 - 2 * c1 + 28 * t1 - 8 * c1 ** 2 + 8 * ep2
                     + 24 * t1 ** 2) * d ** 5 / 120) / cosf
    return math.degrees(lat), math.degrees(lon)


def main():
    print("Traukiu sluoksnį 211 (gyventojai 1 ha)…")
    gyv = gauti(SL_GYVENTOJAI, "OBJECTID,gyv_sk_1ha")
    celes = isskaidyti_i_celes(gyv)
    zinomos = [c for c in celes if c[2] != "<11"]
    cenzuruotos = [c for c in celes if c[2] == "<11"]
    print(f"  poligonų {len(gyv)}, celių {len(celes)}: "
          f"žinomų {len(zinomos)}, cenzūruotų „<11“ {len(cenzuruotos)}")

    print("Traukiu sluoksnį 22 (BP 2021 zonos)…")
    bp = BpZonos(gauti(SL_BP, "OBJECTID,FUNKC_ZON",
                       {"maxAllowableOffset": 5, "geometryPrecision": 1}))

    rezultatas = []
    for cx, cy, v in zinomos:
        lat, lng = lks_i_wgs(cx, cy)
        rezultatas.append([round(lat, 5), round(lng, 5), int(v)])
    itraukta_cenz = 0
    for cx, cy, _ in cenzuruotos:
        if bp.dalis(cx, cy) >= BP_MIN_DALIS:
            lat, lng = lks_i_wgs(cx, cy)
            rezultatas.append([round(lat, 5), round(lng, 5), CENZ_IVERTIS])
            itraukta_cenz += 1
    rezultatas.sort(key=lambda c: (-c[0], c[1]))

    suma = sum(c[2] for c in rezultatas)
    suma_zinoma = sum(int(v) for _, _, v in zinomos)

    def sk(n):  # tūkstančių skirtukas – tarpas
        return f"{n:,.0f}".replace(",", " ")
    dokumentas = {
        "_pastaba": (
            "Gyvenamoji maskė white spots skaičiavimui: 100x100 m celės "
            "[lat, lng, gyventojai]. Celės su žinomu skaičiumi (>=11 gyv./ha) "
            "įtrauktos visos; cenzūruotos šaltinio celės („<11“ gyv./ha) "
            "įtrauktos tik kur >=10 % celės dengia BP 2021 gyvenamoji/centrų/"
            "paslaugų zona, joms priskirtas įvertis 4,5 gyv. (tikrasis "
            "skaičius 1–10 nežinomas). Gyventojai pagal deklaruotą gyvenamąją "
            "vietą, todėl suma mažesnė už faktinį Vilniaus gyventojų skaičių; "
            "sluoksnio duomenų data servise nenurodyta. "
            f"Celių {len(rezultatas)} (žinomų {len(zinomos)}, cenzūruotų su "
            f"įverčiu {itraukta_cenz}), gyventojų suma {sk(suma)} "
            f"(iš jų žinoma {sk(suma_zinoma)})."),
        "saltinis": (
            "Vilniaus miesto savivaldybės GIS, gis.vplanas.lt, servisas "
            "Interaktyvus_zemelapis2/Planavimas_ir_statyba_VMSA/MapServer, "
            "sluoksnis 211 „Gyventojų skaičius 1 ha pagal deklaruotą "
            "gyvenamąją vietą“ ir sluoksnis 22 „BP 2021 funkcinės zonos“; "
            "generuoja maske.py"),
        "sugeneruota": dt.date.today().isoformat(),
        "cele_m": 100,
        "celes": rezultatas,
    }
    REZULTATAS.parent.mkdir(exist_ok=True)
    with open(REZULTATAS, "w", encoding="utf-8") as fh:
        json.dump(dokumentas, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")
    dydis = REZULTATAS.stat().st_size
    print(f"Įrašyta {REZULTATAS}: celių {len(rezultatas)} "
          f"(žinomų {len(zinomos)}, cenzūruotų {itraukta_cenz} "
          f"iš {len(cenzuruotos)}), gyventojų {suma:,.0f} "
          f"(žinoma {suma_zinoma:,}), maks. celė "
          f"{max(c[2] for c in rezultatas)}, failas {dydis:,} B")


if __name__ == "__main__":
    main()
