#!/usr/bin/env python3
"""NT Griausmas: surenka Vilniaus savivaldybės GIS atvirus duomenis.

Šaltiniai (Vilniaus miesto savivaldybės GIS, ArcGIS REST):
  sluoksnis 127 – priešprojektiniai pasiūlymai (viešinami projektai),
  sluoksnis 13  – išduoti leidimai statyti (nuo 2022 m.).
Rezultatas: data/projektai.geojson žemėlapiui index.html.

Asmens duomenys: statytojo laukas viešoje paslaugoje tuščias ir jo neimame.
Projekto vadovo vardą sutrumpiname iki inicialo ir pavardės.
Projekto autorius skelbiamas kaip šaltinyje (profesinė informacija).
"""
import datetime as dt
import json
import re
import time
import urllib.parse
import urllib.request
import sys
from pathlib import Path

BASE = ("https://gis.vplanas.lt/arcgis/rest/services/Interaktyvus_zemelapis2/"
        "Planavimas_ir_statyba_VMSA/MapServer")

LAUKAI = ("OBJECTID,OBJ_PAV,GATVE,NR,GYVENVIETE,SENIDUOM,PRASYMO_NR,PRASYMO_DATA,"
          "LEIDIMO_NR,LEIDIMO_DATA,LEIDIMO_TIPAS,LEIDIMO_BUSENA,PATEIK_PAT_DATA,"
          "PROJEKTO_NR_DATA,KADASTRO_NR,STATINIAI,NAUJI_STATINIAI,PASTABA,"
          "Shape_Area,HYPERLINK,PROJVAD,AUTOR")

NUO = 2022

# Komerciniai pavadinimai: žmonės ieško „Sakai“, o savivaldybės bazėje –
# oficialus statybos projekto pavadinimas pagal adresą. Raktas – objekto ID
# (sluoksnis-OBJECTID), reikšmė – (komercinis pavadinimas, sinonimai paieškai).
KOMERCINIAI = {
    "13-54438": ("Sakai – Upės namai", "sakai saku upes namai jelskio lazdynai darnu"),
    "13-55611": ("Sakai – Miško vilos I", "sakai saku misko vilos parodu lazdynai darnu"),
    "13-57013": ("Sakai – Miško vilos II", "sakai saku misko vilos jelskio lazdynai darnu"),
    "13-56609": ("Sakai (K. Jelskio g. 26)", "sakai saku jelskio lazdynai darnu"),
}
# Maži privatūs namai žemėlapio nepuošia ir kelia privatumo klausimų.
MAZI = ("vieno buto", "vienbu", "dviejų butų", "dvibu", "sodo nam",
        "pagalbinio ūkio", "pagalbinės paskirties")


# --- Tipo klasifikacija (paprastos taisyklės pagal pavadinimą ir statinius) ---
# Eilės tvarka svarbi: gyvenamasis pirmiausia, kad mišrūs projektai su
# daugiabučiu nebūtų priskirti komerciniams dėl pirmo aukšto prekybos.
TIPO_TAISYKLES = (
    ("gyvenamasis", r"gyvenam|daugiabut|būst|kotedž|butų pastat"),
    ("komercinis", r"prekybos|administracin|biur|sandėl|gamyb|pramonės|viešbut|"
                   r"paslaug|maitin|degalin|logistik|verslo|parduotuv|restoran|"
                   r"kavin|salonas|servisas|viešbuč"),
    ("visuomeninis_kita", r"mokykl|daržel|ligonin|poliklin|universitet|sporto|"
                          r"kultūr|muziej|bažnyč|visuomenin|mokslo|gydymo|"
                          r"socialin|bendruomen|bibliotek|teatr|stadion|basein|"
                          r"kongres|parkas|skveras|kapin"),
    ("infrastruktura", r"gatv|kelias|kelio|tilt|tinkl|inžinerin|takas|takai|"
                       r"aikštel|stovėjimo|vandentiek|nuotek|šilumos|elektros|"
                       r"dujotiek|ryšių|apšviet|viaduk|tunel|krantinė|užtvank|"
                       r"siurblin|valykla|įvažiav|privažiav"),
)


def klasifikuoti(p):
    """Tipas: gyvenamasis / komercinis / infrastruktura / visuomeninis_kita.

    Pirma žiūrimas objekto pavadinimas; jei jame tipo nėra – statinių
    sąrašas (bet inžineriniai tinklai ten beveik visada, todėl iš statinių
    infrastruktūros nespėjame). Nepavykus – visuomeninis_kita.
    """
    pavadinimas = (p.get("OBJ_PAV") or "").lower()
    for tipas, raštas in TIPO_TAISYKLES:
        if re.search(raštas, pavadinimas):
            return tipas
    statiniai = (p.get("STATINIAI") or "").lower()
    for tipas, raštas in TIPO_TAISYKLES[:3]:
        if re.search(raštas, statiniai):
            return tipas
    return "visuomeninis_kita"


def etapas(p):
    """Etapas iš turimų duomenų. Savivaldybės GIS neturi statybos eigos,
    todėl 'statomas' ir 'uzbaigtas' iš šio šaltinio nenustatomi."""
    return "leidimas" if p.get("STATUSAS") == "isduotas" else "pasiulymai"


def gauti(sluoksnis, where):
    """Visos eilutės iš sluoksnio, puslapiuojant po 1000."""
    visi, nuo = [], 0
    while True:
        q = urllib.parse.urlencode(dict(
            where=where, outFields=LAUKAI, outSR=4326, f="geojson",
            orderByFields="OBJECTID", resultOffset=nuo, resultRecordCount=1000,
            geometryPrecision=5, maxAllowableOffset=0.00005))
        req = urllib.request.Request(f"{BASE}/{sluoksnis}/query?{q}",
                                     headers={"User-Agent": "NT-Griausmas/1.0"})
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
    return visi


def data(ms):
    if not ms:
        return None
    return (dt.datetime(1970, 1, 1) + dt.timedelta(milliseconds=ms)).date().isoformat()


def vadovas(v):
    """„Vardas Pavardė“ -> „V. Pavardė“; jau sutrumpintą palieka."""
    if not v:
        return None
    v = " ".join(str(v).split()).strip(" ,;")
    dalys = v.split()
    if len(dalys) >= 2 and len(dalys[0]) > 1 and dalys[0][0].isupper():
        return f"{dalys[0][0]}. {' '.join(dalys[1:])}"
    return v


def valyti(v):
    if v is None:
        return None
    v = " ".join(str(v).split()).strip()
    return v or None


def parengti(f, saltinis):
    p = f["properties"]
    for laukas in ("PRASYMO_DATA", "LEIDIMO_DATA", "PATEIK_PAT_DATA"):
        p[laukas] = data(p.get(laukas))
    for laukas in ("OBJ_PAV", "GATVE", "NR", "GYVENVIETE", "PRASYMO_NR",
                   "LEIDIMO_NR", "LEIDIMO_TIPAS", "LEIDIMO_BUSENA",
                   "PROJEKTO_NR_DATA", "KADASTRO_NR", "STATINIAI",
                   "NAUJI_STATINIAI", "PASTABA", "AUTOR"):
        p[laukas] = valyti(p.get(laukas))
    p["PROJVAD"] = vadovas(p.get("PROJVAD"))
    if p.get("Shape_Area"):
        p["Shape_Area"] = round(float(p["Shape_Area"]))
    # Nuoroda tik jei tikras http(s) adresas.
    h = valyti(p.get("HYPERLINK"))
    p["HYPERLINK"] = h if h and h.startswith(("http://", "https://")) else None
    # Vienas statusas abiem sluoksniams.
    if saltinis == 13 or p.get("LEIDIMO_DATA") or p.get("SENIDUOM") == 110:
        p["STATUSAS"] = "isduotas"
    else:
        p["STATUSAS"] = "viesinamas"
    p["SALTINIS"] = saltinis
    p["ETAPAS"] = etapas(p)
    p["TIPAS"] = klasifikuoti(p)
    # Stabilus ID dalijimosi nuorodai ?objektas=
    p["ID"] = f"{saltinis}-{p['OBJECTID']}"
    # Adresas be dubliuojamo miesto („J. Jasinskio g. 16, Vilnius, Vilnius“).
    if p.get("GATVE"):
        p["GATVE"] = re.sub(r"(,\s*Vilnius)+$", "", p["GATVE"]).strip(" ,")
    # Komercinis pavadinimas ir sinonimai paieškai.
    komercinis = KOMERCINIAI.get(p["ID"])
    if komercinis:
        p["KOMERCINIS_PAV"] = komercinis[0]
    # Paieškos tekstas mažosiomis raidėmis be diakritikų.
    tekstas = " ".join(str(p.get(k) or "") for k in
                       ("OBJ_PAV", "KOMERCINIS_PAV", "GATVE", "NR", "GYVENVIETE",
                        "AUTOR", "PROJVAD", "KADASTRO_NR"))
    if komercinis:
        tekstas += " " + komercinis[1]
    p["PAIESKA"] = be_diakritiku(tekstas.lower())
    return f


def be_diakritiku(s):
    return s.translate(str.maketrans("ąčęėįšųūž", "aceeisuuz"))


def mazas(p):
    pavadinimas = (p.get("OBJ_PAV") or "").lower()
    return any(m in pavadinimas for m in MAZI)


def main():
    viesinami = gauti(127, "SENIDUOM IN (100,110)")
    leidimai = gauti(13, f"LEIDIMO_DATA >= DATE '{NUO}-01-01'")
    print(f"Gauta: viešinamų {len(viesinami)}, leidimų {len(leidimai)}")

    atrinkti, matyti = [], set()
    # Pirma leidimai (turtingesni duomenys), tada viešinami be dublikatų.
    for f in leidimai:
        f = parengti(f, 13)
        if mazas(f["properties"]):
            continue
        raktas = f["properties"].get("LEIDIMO_NR") or f["properties"]["ID"]
        if raktas in matyti:
            continue
        matyti.add(raktas)
        atrinkti.append(f)
    n_leidimu = len(atrinkti)
    for f in viesinami:
        f = parengti(f, 127)
        p = f["properties"]
        if mazas(p):
            continue
        raktas = p.get("LEIDIMO_NR")
        if raktas and raktas in matyti:
            continue
        # Dublikatas pagal adresą ir pavadinimą su jau įtrauktu leidimu.
        adresas = (p.get("GATVE"), p.get("NR"), (p.get("OBJ_PAV") or "")[:60])
        if adresas in matyti:
            continue
        matyti.add(adresas)
        atrinkti.append(f)

    if not atrinkti:
        raise SystemExit("Negauta įrašų, senų duomenų neperrašau.")
    Path("data").mkdir(exist_ok=True)
    Path("data/projektai.geojson").write_text(
        json.dumps({"type": "FeatureCollection",
                    "sugeneruota": dt.date.today().isoformat(),
                    "features": atrinkti},
                   ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    su_nuoroda = sum(1 for f in atrinkti if f["properties"].get("HYPERLINK"))
    print(f"Atrinkta {len(atrinkti)} (leidimų {n_leidimu}, "
          f"viešinamų {len(atrinkti) - n_leidimu}), su dokumentų nuoroda {su_nuoroda}")


def esami():
    """Be tinklo: prideda ETAPAS/TIPAS prie esamo data/projektai.geojson."""
    kelias = Path("data/projektai.geojson")
    d = json.loads(kelias.read_text(encoding="utf-8"))
    for f in d["features"]:
        p = f["properties"]
        p["ETAPAS"] = etapas(p)
        p["TIPAS"] = klasifikuoti(p)
        if p.get("GATVE"):
            p["GATVE"] = re.sub(r"(,\s*Vilnius)+$", "", p["GATVE"]).strip(" ,")
        komercinis = KOMERCINIAI.get(p.get("ID"))
        if komercinis:
            p["KOMERCINIS_PAV"] = komercinis[0]
        tekstas = " ".join(str(p.get(k) or "") for k in
                           ("OBJ_PAV", "KOMERCINIS_PAV", "GATVE", "NR",
                            "GYVENVIETE", "AUTOR", "PROJVAD", "KADASTRO_NR"))
        if komercinis:
            tekstas += " " + komercinis[1]
        p["PAIESKA"] = be_diakritiku(tekstas.lower())
    kelias.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")),
                      encoding="utf-8")
    from collections import Counter
    print("Etapai:", dict(Counter(f["properties"]["ETAPAS"] for f in d["features"])))
    print("Tipai:", dict(Counter(f["properties"]["TIPAS"] for f in d["features"])))


if __name__ == "__main__":
    esami() if "--esami" in sys.argv else main()
