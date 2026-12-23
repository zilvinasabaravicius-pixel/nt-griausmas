#!/usr/bin/env python3
"""Surenka priešprojektinius pasiūlymus (be asmens duomenų) į data/projektai.geojson."""
import datetime as dt, json, time, urllib.parse, urllib.request
from pathlib import Path

URL = ("https://gis.vplanas.lt/arcgis/rest/services/Interaktyvus_zemelapis2/"
       "Planavimas_ir_statyba_VMSA/MapServer/127/query")
# Tik šie laukai. Statytojų ir žmonių vardų neimame.
LAUKAI = "OBJECTID,PRM_ID,OBJ_PAV,GATVE,NR,SENIDUOM,PRASYMO_DATA,LEIDIMO_DATA,KADASTRO_NR"
NUO = 2022
MAZI = ("vieno buto", "vienbu", "dviejų butų", "dvibu", "sodo nam")


def gauti(nuo):
    q = urllib.parse.urlencode(dict(
        where="SENIDUOM IN (100,110)", outFields=LAUKAI, outSR=4326, f="geojson",
        orderByFields="OBJECTID", resultOffset=nuo, resultRecordCount=1000,
        geometryPrecision=6))
    req = urllib.request.Request(URL + "?" + q, headers={"User-Agent": "NT-Griausmas/1.0"})
    with urllib.request.urlopen(req, timeout=120) as r:
        d = json.load(r)
    if "features" not in d:
        raise RuntimeError(str(d)[:300])
    return d["features"]


def data(ms):
    if ms is None:
        return None
    return (dt.datetime(1970, 1, 1) + dt.timedelta(milliseconds=ms)).date().isoformat()


def main():
    visi, nuo = [], 0
    while True:
        dalis = gauti(nuo)
        if not dalis:
            break
        visi += dalis
        nuo += len(dalis)
        time.sleep(1)
    atrinkti = []
    for f in visi:
        p = f["properties"]
        p["PRASYMO_DATA"], p["LEIDIMO_DATA"] = data(p.get("PRASYMO_DATA")), data(p.get("LEIDIMO_DATA"))
        naujausia = p["LEIDIMO_DATA"] or p["PRASYMO_DATA"] or ""
        if any(m in (p.get("OBJ_PAV") or "").lower() for m in MAZI):
            continue
        if p.get("SENIDUOM") == 110 and naujausia < str(NUO):
            continue
        atrinkti.append(f)
    if not atrinkti:
        raise SystemExit("Negauta įrašų, senų duomenų neperrašau.")
    Path("data").mkdir(exist_ok=True)
    Path("data/projektai.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": atrinkti},
                   ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Gauta {len(visi)}, atrinkta {len(atrinkti)}")


if __name__ == "__main__":
    main()
    import papildomi
    papildomi.main()
