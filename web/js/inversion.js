// ======================= INVERSIÓN =======================
const colorFor = (v, max) => {
  if (!v) return "#6b7280";
  const t = Math.sqrt(v / max), stops = ["#2c7bb6", "#abd9e9", "#ffffbf", "#fdae61", "#d7191c"];
  return stops[Math.min(stops.length - 1, Math.floor(t * (stops.length - 1) + 0.5))];
};
const titularColor = { "Administración General del Estado": "#7c3aed", "Comunidad Autónoma": "#0891b2", "Diputación Provincial": "#65a30d" };

const cargaInversion = Promise.all(["resumen.json", "heat.json", "actuaciones.geojson", "red_base.geojson"].map(getJSON))
.then(([res, heat, acts, red]) => {
  // capa base: red interurbana por titular
  const redLayer = L.geoJSON(red, { interactive: false,
    style: f => ({ color: titularColor[f.properties.titular] || "#999", weight: 1, opacity: .45 }) });

  // mapa de calor (peso = euros asignados a cada punto)
  const maxW = Math.max(...heat.map(h => h[2]));
  const heatLayer = L.heatLayer(heat.map(h => [h[0], h[1], Math.sqrt(h[2] / maxW)]),
    { radius: 18, blur: 22, maxZoom: 13, minOpacity: .35,
      gradient: { .2: "#2c7bb6", .4: "#abd9e9", .6: "#ffffbf", .8: "#fdae61", 1: "#d7191c" } });

  // actuaciones: oficiales (boletines) y ampliadas (prensa, Plan Único, plenos, presupuestos)
  const maxEur = Math.max(...acts.features.map(f => f.properties.importe || 0));
  const byRoad = {}, byConc = {};
  const actLayerFor = origen => L.geoJSON(acts, {
    filter: f => f.properties.origen === origen,
    style: f => ({ color: colorFor(f.properties.importe, maxEur), weight: f.properties.importe ? (origen === "oficial" ? 6 : 4) : 4,
      opacity: .95, dashArray: f.properties.importe ? null : "6 6" }),
    pointToLayer: (f, ll) => L.circleMarker(ll, { radius: origen === "oficial" ? 8 : 5, color: origen === "oficial" ? "#fff" : "#1d2124",
      weight: origen === "oficial" ? 2 : 1, fillColor: colorFor(f.properties.importe, maxEur), fillOpacity: .9 }),
    onEachFeature: (f, l) => {
      const p = f.properties;
      if (p.ubicacion === "trazado IGN") p.carretera.split(", ").forEach(c => (byRoad[c] ||= []).push(l));
      (p.concellos || []).forEach(c => (byConc[c] ||= []).push(l));
      l.bindPopup(`<div style="max-width:300px"><div style="font-weight:600;margin-bottom:4px">${p.carretera}${p.municipios ? ` · ${p.municipios}` : ""}</div>
        Importe: <b>${eur(p.importe)}</b>${p.eur_km ? ` · ${eur(p.eur_km)}/km` : ""}<br>
        ${p.tramo_pk ? `Tramo: ${p.tramo_pk} (${p.longitud_km} km)<br>` : ""}
        ${p.fecha ? `Fecha: ${p.fecha}<br>` : ""}
        Ubicación: ${p.ubicacion}<br>
        <span class="note">${p.origen === "oficial" ? "Dato oficial" : "Dato ampliado"} · ${p.tipo_fuente}</span><br>
        <a href="${p.url}" target="_blank" rel="noopener">Ver fuente (${p.fuente})</a></div>`);
    } });
  const actLayer = actLayerFor("ampliado"), ofiLayer = actLayerFor("oficial");

  vistas.inversion = {
    todas: [redLayer, heatLayer, actLayer, ofiLayer],
    visibles: [redLayer, heatLayer, actLayer, ofiLayer],
    control: L.control.layers(null, {
      "Mapa de calor de inversión (€)": heatLayer,
      "Contratos oficiales (BOP, BOE, TED)": ofiLayer,
      "Inversiones ampliadas (prensa, POS+, plenos, presupuestos)": actLayer,
      "Red interurbana (Estado / Xunta / Deputación)": redLayer,
    }, { collapsed: innerWidth < 800 }),
    leyenda: leyenda(`Inversión<div class="grad"></div><div style="display:flex;justify-content:space-between"><span>menos</span><span>más</span></div>
      <div style="margin-top:6px"><span style="color:#7c3aed">━</span> Estado <span style="color:#0891b2">━</span> Xunta <span style="color:#65a30d">━</span> Deputación</div>
      <div><span style="color:#6b7280">┅</span> sin importe</div>
      <div>● oficial · <span style="font-size:10px">●</span> ampliada</div>`),
  };
  recordarVisibles("inversion");
  const b = L.featureGroup([actLayer, ofiLayer]).getBounds(); if (b.isValid()) map.fitBounds(b.pad(0.1));

  // panel lateral
  document.getElementById("k-total").textContent = eur(res.total);
  document.getElementById("k-n").textContent = res.n_actuaciones;
  document.getElementById("k-roads").textContent = res.ranking_carreteras.length;
  document.getElementById("k-conc").textContent = res.ranking_concellos.length;
  document.getElementById("k-orig").textContent = `${res.n_oficiales} / ${res.n_ampliadas}`;
  rankList("rank", res.ranking_carreteras, byRoad, 25, "importe", eur);
  rankList("rank-conc", res.ranking_concellos, byConc, 25, "importe", eur);
  const sinImporte = acts.features.filter(f => !f.properties.importe).map(f => f.properties);
  document.getElementById("nogeo").innerHTML = [...sinImporte, ...res.sin_ubicacion].map(p => `
    <div class="nogeo"><b>${p.carretera}</b> · <a href="${p.url}" target="_blank" rel="noopener">${p.fuente}</a><br><span class="note">${p.importe ? eur(p.importe) : "sin importe publicado"} · ${p.ubicacion}</span></div>`).join("");
})
.catch(e => { document.getElementById("rank").innerHTML = `<li>No se pudieron cargar los datos: ${e.message}</li>`; });
