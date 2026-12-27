#!/usr/bin/env python3
"""NT Griausmas: BP zonos ir DP ribos statiniam vaizdui žemėlapyje.

Šaltinis: Vilniaus miesto savivaldybės GIS (gis.vplanas.lt), paslauga
Interaktyvus_zemelapis2/Planavimas_ir_statyba_VMSA/MapServer:
  sluoksnis 22 – BP 2021 funkcinės zonos su reglamentais,
  sluoksnis 30 – patvirtintų DP galiojimo ribos,
  sluoksnis 42 – rengiamų DP preliminarios galiojimo ribos.
Rezultatas: data/bp-zonos.geojson ir data/dp-ribos.geojson (WGS84,
geometrija supaprastinta ~5 m LKS94 metrais ir konvertuota vietoje).

Failai skirti tik vaizdui ir atsarginei kortelei, kai GIS neatsako –
kortelė paprastai kraunama gyva užklausa iš naršyklės. Sklypų
reglamentai (31/44/53) į statinius failus nededami, tik gyva užklausa.

Saugikliai: tuščias ar per mažas atsakymas senų failų neperrašo;
įrašų skaičiui pasikeitus >10 % nuo esamo failo – sustojama
(--force praleidžia). Abu failai rašomi tik sėkmingai gavus visus
tris sluoksnius, per laikinus failus.
"""
import datetime as dt
import json
import math
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

BASE = ("https://gis.vplanas.lt/arcgis/rest/services/Interaktyvus_zemelapis2/"
        "Planavimas_ir_statyba_VMSA/MapServer")
USER_AGENT = "NT-Griausmas/1.0"
SUPAPRASTINIMAS_M = 5

# Tik vaizdui ir atsarginei kortelei reikalingi laukai.
# Gyva kortelės užklausa naršyklėje ima ir daugiau laukų (naudojimo tipas,
# infrastruktūros koeficientai ir kt.); statiniame faile – tik kortelės branduolys.
BP_LAUKAI = ("OBJECTID,FUNKC_NR,FUNKC_ZON,FON_AUK_SK,MAX_AUK_SK,MAX_AUK_M,"
             "MAX_INTENS,MAX_TANKIS,MIN_SKL_PL,MAX_BUT_SK,MAX_KDANG,"
             "MAX_PR_PL,KITI_R_TXT,PRIORIT")
DP_LAUKAI = ("OBJECTID,PAVADIN,RENGEJAS,ETAPAS,DOKTIPAS,SENIDUOM,REGNR,"
             "RENDOKNR,RENDOKDA,TVDOKNR,TVRDOKDA")
# Mažiausi tikėtini įrašų skaičiai: žemiau – atsakymas laikomas sugedusiu.
MINIMUMAI = {22: 4000, 30: 3000, 42: 300}


def gauti(sluoksnis, laukai):
    """Visos eilutės iš sluoksnio LKS94 (EPSG:3346), puslapiuojant."""
    visi, nuo = [], 0
    while True:
        q = urllib.parse.urlencode(dict(
            where="1=1", outFields=laukai, outSR=3346, f="geojson",
            orderByFields="OBJECTID", resultOffset=nuo, resultRecordCount=1000,
            geometryPrecision=0, maxAllowableOffset=SUPAPRASTINIMAS_M))
        req = urllib.request.Request(f"{BASE}/{sluoksnis}/query?{q}",
                                     headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=180) as r:
            d = json.load(r)
        if "features" not in d:
            raise RuntimeError(f"Sluoksnis {sluoksnis}: {str(d)[:300]}")
        dalis = d["features"]
        if not dalis:
            break
        visi += dalis
        nuo += len(dalis)
        if len(dalis) < 1000:
            break
        time.sleep(0.5)
    if len(visi) < MINIMUMAI[sluoksnis]:
        raise RuntimeError(
            f"Sluoksnis {sluoksnis}: gauta tik {len(visi)} įrašų "
            f"(minimumas {MINIMUMAI[sluoksnis]}), senų duomenų neperrašau.")
    return visi


# --- LKS94 (EPSG:3346, GRS80) -> WGS84: atvirkštinė skersinė Merkatoriaus ---
_A = 6378137.0
_F = 1 / 298.257222101
_E2 = _F * (2 - _F)
_K0 = 0.9998
_LON0 = math.radians(24.0)
_FE = 500000.0


def lks94_i_wgs84(x, y):
    """Grąžina [lng, lat] suapvalinta iki 6 ženklų (~0,1 m)."""
    m = y / _K0
    mu = m / (_A * (1 - _E2 / 4 - 3 * _E2 ** 2 / 64 - 5 * _E2 ** 3 / 256))
    e1 = (1 - math.sqrt(1 - _E2)) / (1 + math.sqrt(1 - _E2))
    fp = (mu + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * math.sin(2 * mu)
          + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32) * math.sin(4 * mu)
          + (151 * e1 ** 3 / 96) * math.sin(6 * mu)
          + (1097 * e1 ** 4 / 512) * math.sin(8 * mu))
    sin_fp, cos_fp, tan_fp = math.sin(fp), math.cos(fp), math.tan(fp)
    c1 = _E2 / (1 - _E2) * cos_fp ** 2
    t1 = tan_fp ** 2
    n1 = _A / math.sqrt(1 - _E2 * sin_fp ** 2)
    r1 = _A * (1 - _E2) / (1 - _E2 * sin_fp ** 2) ** 1.5
    d = (x - _FE) / (n1 * _K0)
    lat = fp - (n1 * tan_fp / r1) * (
        d ** 2 / 2 - (5 + 3 * t1 + 10 * c1 - 4 * c1 ** 2 - 9 * _E2 / (1 - _E2))
        * d ** 4 / 24
        + (61 + 90 * t1 + 298 * c1 + 45 * t1 ** 2 - 252 * _E2 / (1 - _E2)
           - 3 * c1 ** 2) * d ** 6 / 720)
    lng = _LON0 + (d - (1 + 2 * t1 + c1) * d ** 3 / 6
                   + (5 - 2 * c1 + 28 * t1 - 8 * c1 ** 2
                      + 8 * _E2 / (1 - _E2) + 24 * t1 ** 2) * d ** 5 / 120) / cos_fp
    return [round(math.degrees(lng), 6), round(math.degrees(lat), 6)]


def konvertuoti_koordinates(c):
    if isinstance(c[0], (int, float)):
        return lks94_i_wgs84(c[0], c[1])
    return [konvertuoti_koordinates(v) for v in c]


def data(ms):
    if not ms:
        return None
    return (dt.datetime(1970, 1, 1) + dt.timedelta(milliseconds=ms)).date().isoformat()


def valyti(v):
    """Tuščios reikšmės išmetamos, tekstas apkarpomas, float artefaktai
    (0,8000000119) apvalinami."""
    if v is None:
        return None
    if isinstance(v, str):
        v = " ".join(v.split()).strip()
        return v or None
    if isinstance(v, float):
        if v == int(v):
            return int(v)
        return round(v, 3)
    return v


def parengti(f, papildomi=None):
    p = {}
    for k, v in f["properties"].items():
        if k in ("RENDOKDA", "TVRDOKDA"):
            v = data(v)
        v = valyti(v)
        if v is not None:
            p[k] = v
    if papildomi:
        p.update(papildomi)
    g = f.get("geometry")
    if g and g.get("coordinates"):
        g = {"type": g["type"],
             "coordinates": konvertuoti_koordinates(g["coordinates"])}
    return {"type": "Feature", "geometry": g, "properties": p}


def patikrinti_pokyti(kelias, naujas_kiekis, force):
    if not kelias.exists():
        return
    try:
        senas = len(json.loads(kelias.read_text(encoding="utf-8"))["features"])
    except Exception:
        return
    if senas and abs(naujas_kiekis - senas) / senas > 0.10:
        zinute = (f"{kelias}: įrašų {senas} -> {naujas_kiekis} "
                  f"(pokytis >10 %)")
        if not force:
            raise SystemExit(zinute + ", neperrašau (praleisti: --force).")
        print("ĮSPĖJIMAS:", zinute)


def rasyti(kelias, features, saltinis, papildomi=None):
    dokumentas = {"type": "FeatureCollection",
                  "sugeneruota": dt.date.today().isoformat(),
                  "saltinis": saltinis,
                  "features": features}
    if papildomi:
        dokumentas.update(papildomi)
    turinys = json.dumps(dokumentas, ensure_ascii=False, separators=(",", ":"))
    laikinas = kelias.with_suffix(".geojson.tmp")
    laikinas.write_text(turinys, encoding="utf-8")
    return laikinas


def main():
    force = "--force" in sys.argv
    bp = [parengti(f) for f in gauti(22, BP_LAUKAI)]
    print(f"BP zonos: {len(bp)}")
    patvirtintos = [parengti(f, {"BUSENA": "patvirtintas"})
                    for f in gauti(30, DP_LAUKAI)]
    print(f"DP patvirtintos ribos: {len(patvirtintos)}")
    rengiamos = [parengti(f, {"BUSENA": "rengiamas"})
                 for f in gauti(42, DP_LAUKAI)]
    print(f"DP rengiamos ribos: {len(rengiamos)}")
    dp = patvirtintos + rengiamos

    Path("data").mkdir(exist_ok=True)
    bp_kelias, dp_kelias = Path("data/bp-zonos.geojson"), Path("data/dp-ribos.geojson")
    patikrinti_pokyti(bp_kelias, len(bp), force)
    patikrinti_pokyti(dp_kelias, len(dp), force)
    # Rašome į laikinus ir pervadiname tik abu parengus.
    # Tekstiniai reglamentai kartojasi (513 unikalių 4 339 įrašams) –
    # dedame žodyną, įraše lieka KITI_R_TXT_IDX; naršyklė įkelta išskleidžia.
    zodynas, indeksai = [], {}
    for f in bp:
        tekstas = f["properties"].pop("KITI_R_TXT", None)
        if tekstas:
            if tekstas not in indeksai:
                indeksai[tekstas] = len(zodynas)
                zodynas.append(tekstas)
            f["properties"]["KITI_R_TXT_IDX"] = indeksai[tekstas]
    bp_tmp = rasyti(bp_kelias, bp, "Vilniaus savivaldybės GIS, sluoksnis 22 "
                    "(BP 2021 funkcinės zonos), ribos supaprastintos ~5 m",
                    {"tekstiniai_reglamentai": zodynas})
    dp_tmp = rasyti(dp_kelias, dp, "Vilniaus savivaldybės GIS, sluoksniai 30 "
                    "(patvirtintos DP ribos) ir 42 (rengiamos), DP duomenys "
                    "iki 2026-06, ribos supaprastintos ~5 m")
    bp_tmp.replace(bp_kelias)
    dp_tmp.replace(dp_kelias)
    print(f"Įrašyta: {bp_kelias} ({bp_kelias.stat().st_size} B), "
          f"{dp_kelias} ({dp_kelias.stat().st_size} B)")


if __name__ == "__main__":
    main()
