#!/usr/bin/env node
/* BP/DP kortelės logikos testai: grynos funkcijos iš index.html
   (BPDP-PURE blokas) + gyvos užklausos į gis.vplanas.lt 5 taškuose:
   gyvenamoji zona, miškas, gatvė/koridorius, patvirtintas DP,
   rengiamas DP. Paleidimas: node bp-dp-test.js */
'use strict';
const fs = require('fs');
const assert = require('assert');

const html = fs.readFileSync(__dirname + '/index.html', 'utf8');
const pradzia = html.indexOf('/* BPDP-PURE-START');
const pabaiga = html.indexOf('/* BPDP-PURE-END */');
assert(pradzia > 0 && pabaiga > pradzia, 'BPDP-PURE blokas nerastas');
const esc = v => String(v ?? '').replace(/[&<>"]/g,
  c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
const grynas = html.slice(html.indexOf('*/', pradzia) + 2, pabaiga);
const api = new Function('esc', grynas + `
  return {BP_ZONOS, bpGrupe, bpSpalva, bpSkaicius, bpData, bpRikiuotiDp,
          bpSkaiciuoti, bpGisUrl, bpDedupeSklypai, bpKortelesHtml};`)(esc);

/* --- Vienetiniai patikrinimai --- */
assert.strictEqual(api.bpGrupe('U_GG_M_F'), 'gyv-mazas');
assert.strictEqual(api.bpGrupe('U_GG_I_F'), 'gyv-intensyvus');
assert.strictEqual(api.bpGrupe('MI_F'), 'zeldynai');
assert.strictEqual(api.bpGrupe('U_IK_F'), 'kita');
assert.strictEqual(api.bpGrupe(null), 'kita');
assert.strictEqual(api.bpGrupe('NEZINOMAS'), 'kita');
assert.strictEqual(api.bpSkaicius(0.8000000119), '0,8'); /* float artefaktas */
assert.strictEqual(api.bpSkaicius(0), 'nenustatyta');
assert.strictEqual(api.bpSkaicius(null), 'nenustatyta');
assert.strictEqual(api.bpSkaicius(2.5), '2,5');
assert.strictEqual(api.bpData(1740088800000), '2025 m. vasario 20 d.');
assert.strictEqual(api.bpData('2026-06-14'), '2026 m. birželio 14 d.');
const rikiuota = api.bpRikiuotiDp(
  [{TVRDOKDA: '2020-01-01'}, {TVRDOKDA: '2026-06-14'}, {TVRDOKDA: null}],
  'patvirtintas');
assert.strictEqual(rikiuota[0].TVRDOKDA, '2026-06-14');
assert.deepStrictEqual(api.bpSkaiciuoti(1000, 0.8, 40),
  {bendras: 800, uzstatymo: 400, aukstai: 2});
assert.strictEqual(api.bpSkaiciuoti(0, 0.8, 40), null);
assert.strictEqual(api.bpSkaiciuoti('abc', 0.8, 40), null);
assert.strictEqual(api.bpSkaiciuoti(1000, null, 40).bendras, null);
console.log('Vienetiniai patikrinimai: OK');

/* --- Taškai iš statinių duomenų (poligono vidus) --- */
function taskasZiede(pt, ziedas) {
  let viduje = false;
  for (let i = 0, j = ziedas.length - 1; i < ziedas.length; j = i++) {
    const [xi, yi] = ziedas[i], [xj, yj] = ziedas[j];
    if (((yi > pt[1]) !== (yj > pt[1])) &&
        (pt[0] < (xj - xi) * (pt[1] - yi) / (yj - yi) + xi)) viduje = !viduje;
  }
  return viduje;
}
function vidinisTaskas(f) {
  const g = f.geometry;
  const poligonai = g.type === 'MultiPolygon' ? g.coordinates : [g.coordinates];
  for (const pol of poligonai) {
    const xs = pol[0].map(c => c[0]), ys = pol[0].map(c => c[1]);
    for (let i = 1; i < 20; i++) for (let j = 1; j < 20; j++) {
      const pt = [Math.min(...xs) + i / 20 * (Math.max(...xs) - Math.min(...xs)),
                  Math.min(...ys) + j / 20 * (Math.max(...ys) - Math.min(...ys))];
      if (taskasZiede(pt, pol[0]) &&
          !pol.slice(1).some(z => taskasZiede(pt, z)))
        return [Math.round(pt[1] * 1e5) / 1e5, Math.round(pt[0] * 1e5) / 1e5];
    }
  }
  return null;
}
const bpDuomenys = JSON.parse(fs.readFileSync(__dirname + '/data/bp-zonos.geojson', 'utf8'));
const dpDuomenys = JSON.parse(fs.readFileSync(__dirname + '/data/dp-ribos.geojson', 'utf8'));
assert.strictEqual(bpDuomenys.features.length, 5651, 'BP zonų skaičius');
assert.strictEqual(
  dpDuomenys.features.filter(f => f.properties.BUSENA === 'patvirtintas').length,
  4121, 'DP patvirtintų ribų skaičius');
assert.strictEqual(
  dpDuomenys.features.filter(f => f.properties.BUSENA === 'rengiamas').length,
  670, 'DP rengiamų ribų skaičius');
console.log('Statinių failų skaičiai: BP 5651, DP patvirtintos 4121, rengiamos 670: OK');

const BP_LAUKAI = 'OBJECTID,FUNKC_NR,FUNKC_ZON,MAX_INTENS,MAX_TANKIS,MAX_AUK_M,' +
  'MAX_AUK_SK,MIN_SKL_PL,MAX_PR_PL,PRIORIT,KITI_R_TXT';
const DP_LAUKAI = 'OBJECTID,PAVADIN,RENGEJAS,ETAPAS,DOKTIPAS,SENIDUOM,REGNR,' +
  'RENDOKNR,RENDOKDA,TVDOKNR,TVRDOKDA';
const SK_LAUKAI = 'OBJECTID,PAVADIN,NR,PLOTAS,PNAUDPOB,AUKSNUO,AUKSIKI,' +
  'AUKSSTAT,UZSTATPR,UZSTSAN';
async function gis(sluoksnis, lat, lng, laukai, atstumas) {
  const r = await fetch(api.bpGisUrl(sluoksnis, lat, lng, laukai, atstumas),
    {headers: {'User-Agent': 'NT-Griausmas/1.0'}});
  assert(r.ok, `GIS sluoksnis ${sluoksnis}: HTTP ${r.status}`);
  const d = await r.json();
  assert(!d.error, `GIS sluoksnis ${sluoksnis}: ${JSON.stringify(d.error)}`);
  return (d.features || []).map(f => f.attributes);
}
async function kortele(lat, lng) {
  const [bp, patv, reng, sk31, sk44, sk53] = await Promise.all([
    gis(22, lat, lng, BP_LAUKAI), gis(30, lat, lng, DP_LAUKAI),
    gis(42, lat, lng, DP_LAUKAI), gis(31, lat, lng, SK_LAUKAI),
    gis(44, lat, lng, SK_LAUKAI), gis(53, lat, lng, SK_LAUKAI)]);
  let artimiausia = null, atstumas = null;
  if (bp[0] && (bp[0].FUNKC_ZON === 'U_IK_F' || !bp[0].FUNKC_ZON)) {
    const aplink = await gis(22, lat, lng, BP_LAUKAI, 150);
    artimiausia = aplink.find(p => p.FUNKC_ZON && p.FUNKC_ZON !== 'U_IK_F') || null;
    atstumas = artimiausia ? 42 : null; /* testui svarbu, kad zona rasta */
  }
  const sklypai = api.bpDedupeSklypai([
    ...sk31.map(p => ({...p, BUSENA: 'patvirtintas'})),
    ...sk44.map(p => ({...p, BUSENA: 'rengiamas'})),
    ...sk53.map(p => ({...p, BUSENA: 'rengiamas'}))]);
  const duomenys = {lat, lng, bp: bp[0] || null, bpArtimiausia: artimiausia,
    bpAtstumasM: atstumas,
    dpPatvirtinti: api.bpRikiuotiDp(patv, 'patvirtintas'),
    dpRengiami: api.bpRikiuotiDp(reng, 'rengiamas'),
    sklypai, saltinis: 'gyvas'};
  return {...duomenys, html: api.bpKortelesHtml(duomenys)};
}
function patikrintiBendra(k, pavadinimas) {
  k.html = k.html.replace(/\s+/g, ' ');
  assert(k.html.includes('DP duomenys iki 2026-06'), pavadinimas + ': DP data');
  assert(k.html.includes('T00086338'), pavadinimas + ': TPD numeris');
  assert(k.html.includes('planuojustatau.lt'), pavadinimas + ': planuojustatau');
  assert(k.html.includes('nėra teisinė konsultacija'), pavadinimas + ': teisinė pastaba');
  assert(!k.html.includes('0,8000000'), pavadinimas + ': float artefaktas');
  console.log(`${pavadinimas}: BP=${k.bp ? k.bp.FUNKC_ZON + ' ' + (k.bp.FUNKC_NR || '') : 'nėra'}` +
    ` intens=${k.bp ? k.bp.MAX_INTENS : '-'} DP patv=${k.dpPatvirtinti.length}` +
    ` reng=${k.dpRengiami.length} sklypų=${k.sklypai.length}`);
}

(async () => {
  /* 1. Gyvenamoji zona */
  const gyvF = bpDuomenys.features.find(f =>
    f.properties.FUNKC_ZON === 'U_GG_M_F' && f.properties.MAX_INTENS);
  const [gLat, gLng] = vidinisTaskas(gyvF);
  const gyv = await kortele(gLat, gLng);
  patikrintiBendra(gyv, `1 Gyvenamoji (${gLat},${gLng})`);
  assert.strictEqual(gyv.bp.FUNKC_ZON, 'U_GG_M_F');
  assert(gyv.html.includes('Mažo užstatymo intensyvumo'));
  assert(gyv.html.includes('bp-plotas'), 'skaičiuoklė kortelėje');
  const s = api.bpSkaiciuoti(1000, gyv.bp.MAX_INTENS, gyv.bp.MAX_TANKIS);
  assert(s.bendras > 0, 'skaičiuoklė su realiu intensyvumu');
  console.log(`   skaičiuoklė 1000 m² -> bendras ${Math.round(s.bendras)} m²` +
    (s.uzstatymo ? `, užstatymo ${Math.round(s.uzstatymo)} m²` : ''));

  /* 2. Miškas */
  const miskF = bpDuomenys.features.find(f => f.properties.FUNKC_ZON === 'MI_F');
  const [mLat, mLng] = vidinisTaskas(miskF);
  const miskas = await kortele(mLat, mLng);
  patikrintiBendra(miskas, `2 Miškas (${mLat},${mLng})`);
  assert.strictEqual(miskas.bp.FUNKC_ZON, 'MI_F');
  assert(miskas.html.includes('nenustatyta'), 'miške reglamentai nenustatyti');

  /* 3. Gatvė / koridorius (Gedimino pr. ašis) */
  const kor = await kortele(54.6872, 25.2797);
  patikrintiBendra(kor, '3 Koridorius (54.6872,25.2797)');
  assert.strictEqual(kor.bp.FUNKC_ZON, 'U_IK_F');
  assert(kor.html.includes('koridorių'), 'koridorius įvardytas');
  assert(kor.bpArtimiausia, 'artimiausia zona rasta buferiu');
  assert(kor.html.includes('Artimiausia zona'));

  /* 4. Patvirtintas DP su sklypo reglamentais: naujausi DP, lygiagrečiai */
  const patv = dpDuomenys.features
    .filter(f => f.properties.BUSENA === 'patvirtintas')
    .sort((a, b) => (b.properties.TVRDOKDA || '').localeCompare(a.properties.TVRDOKDA || ''));
  let patvK = null;
  for (let i = 0; i < patv.length && !patvK; i += 10) {
    const taskai = patv.slice(i, i + 10).map(f => vidinisTaskas(f)).filter(Boolean);
    const rezultatai = await Promise.all(taskai.map(([la, ln]) => kortele(la, ln)));
    patvK = rezultatai.find(k => k.dpPatvirtinti.length &&
      k.sklypai.some(x => x.BUSENA === 'patvirtintas' && x.UZSTSAN));
  }
  assert(patvK, 'patvirtinto DP su sklypu taškas nerastas');
  patikrintiBendra(patvK, `4 Patvirtintas DP (${patvK.lat},${patvK.lng})`);
  assert(patvK.html.includes('Patvirtintas DP'));
  assert(patvK.html.includes('Sklypo reglamentai'));
  console.log(`   ${patvK.dpPatvirtinti[0].PAVADIN} | įsakymas ` +
    `${patvK.dpPatvirtinti[0].TVDOKNR} | sklypas UZSTSAN=` +
    `${patvK.sklypai.find(x => x.UZSTSAN).UZSTSAN}`);

  /* 5. Rengiamas DP su sklypu (Subačiaus g. 82; 44/53 dubliuojasi) */
  const rengK = await kortele(54.6758, 25.31178);
  patikrintiBendra(rengK, '5 Rengiamas DP (54.6758,25.31178)');
  assert(rengK.dpRengiami.length, 'rengiamas DP rastas');
  assert(rengK.html.includes('Rengiamas DP'));
  assert(rengK.html.includes('Etapas'));
  const rengSklypai = rengK.sklypai.filter(x => x.BUSENA === 'rengiamas');
  assert.strictEqual(rengSklypai.length, 1, '44/53 dublikatas pašalintas');
  assert(rengK.html.includes('Rengiamo DP sklypas'));
  assert(rengK.html.includes('Vienbučių ir dvibučių'), 'naudojimo būdas iškoduotas');
  console.log(`   ${rengK.dpRengiami[0].PAVADIN} | etapas: ` +
    `${rengK.dpRengiami[0].ETAPAS} | įsakymas ${rengK.dpRengiami[0].RENDOKNR}` +
    ` | sklypas UZSTSAN=${rengSklypai[0].UZSTSAN}`);

  /* Statinis atsarginis variantas: HTML pastaba ir duomenys iš failo */
  const statinisHtml = api.bpKortelesHtml({lat: gLat, lng: gLng,
    bp: gyvF.properties, bpArtimiausia: null, bpAtstumasM: null,
    dpPatvirtinti: [], dpRengiami: [], sklypai: [], saltinis: 'statinis'})
    .replace(/\s+/g, ' ');
  assert(statinisHtml.includes('GIS šiuo metu neatsako'));
  assert(statinisHtml.includes('Mažo užstatymo intensyvumo'));
  console.log('Statinis atsarginis variantas: OK');

  console.log('Visi BP/DP testai praėjo.');
})().catch(e => { console.error('TESTAS NEPRAĖJO:', e.message); process.exit(1); });
