// ======================= TRÁFICO =======================
const NIVELES = [
  ["Muy alto", "#bd0026", 5, "≥ 25.000"], ["Alto", "#f03b20", 4, "10.000 – 25.000"], ["Medio", "#fd8d3c", 3, "5.000 – 10.000"],
  ["Bajo", "#fecc5c", 2, "1.000 – 5.000"], ["Muy bajo", "#b8b0a0", 1.5, "< 1.000"]];
const nivel = Object.fromEntries(NIVELES.map(([n, c, w]) => [n, { c, w }]));

const cargaTrafico = Promise.all(["trafico_resumen.json", "trafico_heat.json", "trafico_red.geojson"].map(getJSON))
.then(([res, heat, red]) => {
  // mapa de calor: vehículos·km por celda; se satura en el percentil 99 para que una sola celda no apague el resto
  const ws = heat.map(h => h[2]).sort((a, b) => a - b), tope = ws[Math.floor(ws.length * .99)] || 1;
  const heatLayer = L.heatLayer(heat.map(h => [h[0], h[1], Math.min(1, Math.sqrt(h[2] / tope))]),
    { radius: 14, blur: 18, maxZoom: 14, minOpacity: .25,
      gradient: { .15: "#ffffb2", .35: "#fecc5c", .55: "#fd8d3c", .75: "#f03b20", 1: "#bd0026" } });

  // red coloreada por nivel de tráfico; las carreteras sin aforo, discontinuas
  const byRoad = {};
  const redLayer = L.geoJSON(red, {
    style: f => { const p = f.properties, s = nivel[p.nivel];
      return p.metodo === "sin aforo" ? { color: "#9ca3af", weight: 1.2, opacity: .7, dashArray: "4 4" }
                                      : { color: s.c, weight: s.w, opacity: .9 }; },
    onEachFeature: (f, l) => { const p = f.properties;
      (byRoad[p.carretera] ||= []).push(l);
      l.bindPopup(p.metodo === "sin aforo"
        ? `<b>${p.carretera}</b><br>Sin aforo público.<br>Tráfico <b>muy bajo</b> (estimado: 500 veh/día, no medido).`
        : `<div style="max-width:280px"><b>${p.carretera}</b> · tráfico ${p.nivel.toLowerCase()}<br>
          IMD: <b>${int(p.imd)}</b> veh/día${p.pct_pesados != null ? ` · ${p.pct_pesados.toLocaleString("es-ES")} % pesados` : ""}<br>
          <span class="note">${p.metodo === "aforo en el tramo" ? "Aforo en este tramo" : p.metodo === "aforo más cercano" ? "Aforo más cercano en la misma carretera" : "Media de los aforos de la carretera"} · ${p.fuente}</span></div>`);
    } });

  vistas.trafico = {
    todas: [heatLayer, redLayer], visibles: [heatLayer, redLayer],
    control: L.control.layers(null, {
      "Mapa de calor de tráfico (vehículos·km)": heatLayer,
      "Carreteras por nivel de tráfico (IMD)": redLayer,
    }, { collapsed: innerWidth < 800 }),
    leyenda: leyenda(`Tráfico<div class="grad traf"></div><div style="display:flex;justify-content:space-between"><span>menos</span><span>más concurrido</span></div>
      <div style="margin-top:6px">${NIVELES.map(([n, c]) => `<span class="sw" style="background:${c}"></span>${n}`).join("<br>")}
      <br><span class="sw dash"></span>Sin aforo (muy bajo)</div>`),
  };
  recordarVisibles("trafico");

  // panel lateral
  const kmTot = res.km || 1;
  document.getElementById("t-km").textContent = `${Math.round(100 * res.km_aforo / kmTot)} %`;
  document.getElementById("t-carr").textContent = `${res.carreteras_aforo} / ${res.carreteras}`;
  document.getElementById("t-max").textContent = int(res.imd_max);
  const nAf = f => (res.aforos.find(a => a.fuente.startsWith(f)) || { n: 0 }).n;
  document.getElementById("t-afo").textContent = `${nAf("Ministerio")} / ${nAf("Xunta")}`;
  rankList("t-rank", res.ranking, byRoad, 25, "imd_media", v => int(v) + " veh/día");
  const kmNivel = Object.fromEntries(res.por_nivel.map(r => [r.nivel, r.km]));
  document.getElementById("t-niveles").innerHTML = `<tr><th>Nivel</th><th>IMD (veh/día)</th><th class="n">km</th></tr>` +
    NIVELES.map(([n, c, , rango]) => `<tr><td><span class="sw" style="background:${c}"></span>${n}</td><td>${rango}</td><td class="n">${int(kmNivel[n] || 0)}</td></tr>`).join("");
  const corto = { "Administración General del Estado": "Estado", "Comunidad Autónoma": "Xunta", "Diputación Provincial": "Deputación" };
  document.getElementById("t-cob").innerHTML = `<tr><th>Titular</th><th class="n">km</th><th class="n">con aforo</th></tr>` +
    res.por_titular.map(r => `<tr><td>${corto[r.titular] || r.titular}</td><td class="n">${int(r.km)}</td>
      <td class="n">${r.km ? Math.round(100 * (r.km_aforo || 0) / r.km) : 0} %</td></tr>`).join("") +
    `<tr><td colspan="3" class="note">km de tramos del IGN: en autovías cuentan las dos calzadas.</td></tr>`;
})
.catch(e => { document.getElementById("t-rank").innerHTML = `<li>No se pudieron cargar los datos de tráfico: ${e.message}</li>`; });
