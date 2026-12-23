"""Papildomi sluoksniai. Laukus randa pats ir surašo į data/ataskaita.json."""
import json, re, time, urllib.parse, urllib.request
from pathlib import Path
import atnaujinti as a

BASE = a.URL.rsplit("/", 2)[0]
# raktas: (sluoksnio nr., ar rodyti tik įrašus su data nuo a.NUO)
SLUOKSNIAI = {"leidimai": (13, True), "rengiami": (16, False), "planai": (42, False)}
IMTI = re.compile(r"OBJECTID|PAV|GATVE|^NR$|_NR$|DATA|TIPAS|BUSENA|SENIDUOM|TPD|NUMER")
NEIMTI = re.compile(r"STATYT|PROJVAD|AUTOR|IVED|REDAG|ORGANIZ|RENGEJ|VARD|PAVARD|SAVININK|KODAS|PASTAB|PATIKR|BUTO")
RIBA = 20000


def gauti(url, **p):
    p.setdefault("f", "json")
    req = urllib.request.Request(url + "?" + urllib.parse.urlencode(p), headers={
        "User-Agent": "NT-Griausmas (github.com/zilvinasabaravicius-pixel/nt-griausmas)"})
    with urllib.request.urlopen(req, timeout=180) as r:
        d = json.load(r)
    if "error" in d:
        raise RuntimeError(str(d["error"])[:300])
    return d


def surinkti(nr, pagal_data, info):
    url = f"{BASE}/{nr}"
    meta = gauti(url + "/query", where="1=1", outFields="*",
                 returnGeometry="false", resultRecordCount=1)
    laukai = meta.get("fields") or []
    info.update(laukai=[f["name"] for f in laukai])
    imami = [f["name"] for f in laukai if IMTI.search(f["name"].upper())
             and not NEIMTI.search(f["name"].upper())]
    datos = [f["name"] for f in laukai if f["type"] == "esriFieldTypeDate" and f["name"] in imami]
    oid = next(f["name"] for f in laukai if f["type"] == "esriFieldTypeOID")
    if pagal_data and not datos:
        raise RuntimeError("nerasta datos lauko")
    atrinkti, nuo, viso = [], 0, 0
    while True:
        dalis = gauti(url + "/query", where="1=1", outFields=",".join(imami), outSR=4326,
                      f="geojson", orderByFields=oid, resultOffset=nuo,
                      resultRecordCount=1000, geometryPrecision=5,
                      maxAllowableOffset=0.00002)["features"]
        if not dalis:
            break
        nuo += len(dalis)
        for f in dalis:
            p = f["properties"]
            for d in datos:
                if isinstance(p.get(d), (int, float)):
                    p[d] = a.data(p[d])
            tekstas = " ".join(str(v) for v in p.values()).lower()
            if any(m in tekstas for m in a.MAZI):
                continue
            if pagal_data and max((p.get(d) or "" for d in datos), default="") < str(a.NUO):
                continue
            atrinkti.append(f)
        viso = nuo
        if len(atrinkti) > RIBA:
            raise RuntimeError(f"per daug įrašų (> {RIBA})")
        time.sleep(1)
    info.update(viso=viso, atrinkta=len(atrinkti))
    return atrinkti


def main():
    Path("data").mkdir(exist_ok=True)
    ataskaita = {}
    for raktas, (nr, pagal_data) in SLUOKSNIAI.items():
        info = ataskaita[raktas] = {"sluoksnis": nr}
        try:
            f = surinkti(nr, pagal_data, info)
            if f:
                Path(f"data/{raktas}.geojson").write_text(
                    json.dumps({"type": "FeatureCollection", "features": f},
                               ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        except Exception as e:
            info["klaida"] = str(e)
        print(raktas, info.get("atrinkta"), info.get("klaida", ""))
    Path("data/ataskaita.json").write_text(
        json.dumps(ataskaita, ensure_ascii=False, indent=1), encoding="utf-8")
