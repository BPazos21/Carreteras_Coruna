// ======================= ÍNDICE (INIE) =======================
const PRIORIDAD = [["Muy alta", "#a50026", 5], ["Alta", "#f46d43", 4], ["Media", "#fdc35a", 3], ["Baja", "#91bfdb", 2.5], ["Muy baja", "#4575b4", 2]];
const prio = Object.fromEntries(PRIORIDAD.map(([n, c, w]) => [n, { c, w }]));
const ZOOM_TRAMOS = 12;   // desde este zoom se ve cada tramo de 1 km; por debajo, cada carretera
const dec = (v, d = 1) => v == null ? "s/d" : v.toLocaleString("es-ES", { minimumFractionDigits: d, maximumFractionDigits: d });
const estiloIndice = p => p.inie == null ? { color: "#a8a29e", weight: 1.6, opacity: .8, dashArray: "4 4" }
                                         : { color: prio[p.prioridad].c, weight: prio[p.prioridad].w, opacity: .9 };
const popupTramo = p => `<div style="max-width:300px">
  <div style="font-weight:600;margin-bottom:4px">${p.carretera} · tramo ${p.n}${p.municipio ? ` · ${p.municipio}` : ""}</div>
  ${p.inie == null ? `<b>Sin índice</b><br><span class="note">${p.calidad.replace("sin INIE: ", "")}</span><br>`
    : `INIE: <b>${dec(p.inie)}</b> · prioridad <b>${p.prioridad.toLowerCase()}</b><br>
  <table class="cob" style="margin:6px 0"><tr><th>Factor</th><th class="n">Puntos</th><th class="n">Peso</th></tr>
    <tr><td>Accidentalidad</td><td class="n">${dec(p.s_a)}</td><td class="n">50 %</td></tr>
    <tr><td>Tráfico</td><td class="n">${dec(p.s_t)}</td><td class="n">30 %</td></tr>
    <tr><td>Falta de inversión</td><td class="n">${dec(p.s_i)}</td><td class="n">20 %</td></tr></table>`}
  Accidentes: ${p.mortales == null ? "no situables (carretera sin hitos)" : `<b>${p.mortales}</b> mortales · <b>${p.graves}</b> graves · <b>${p.leves}</b> leves`}
  ${p.tasa != null ? `<br>Tasa: ${dec(p.tasa)} por 10⁸ veh·km` : ""}<br>
  IMD: ${p.imd == null ? "no medida" : `<b>${int(p.imd)}</b> veh/día`} · Inversión: ${p.inversion == null ? "importe no publicado" : `<b>${eur(p.inversion)}</b>`}<br>
  <span class="note">Longitud: ${dec(p.km, 2)} km${p.calidad.startsWith("parcial") ? " · índice sin el factor de inversión" : ""}</span></div>`;
const popupCarretera = p => `<div style="max-width:280px">
  <div style="font-weight:600;margin-bottom:4px">${p.carretera}</div>
  ${p.inie == null ? "<b>Sin índice</b> en ningún tramo (IMD no medida o accidentes no situables).<br>"
    : `INIE medio: <b>${dec(p.inie)}</b> · prioridad <b>${p.prioridad.toLowerCase()}</b><br>INIE máximo de un tramo: <b>${dec(p.inie_max)}</b><br>`}
  Tramos con índice: ${p.n_con_indice} de ${p.n_tramos} (${dec(p.km_con_indice)} de ${dec(p.km)} km)<br>
  ${p.municipios ? `Municipios: ${p.municipios}<br>` : ""}
  <span class="note">Acerca el mapa para ver el índice de cada tramo.</span></div>`;

const cargaIndice = Promise.all(["indice_resumen.json", "indice_carreteras.geojson", "indice_tramos.geojson"].map(getJSON))
.then(([res, carr, tramos]) => {
  const renderer = L.canvas({ padding: .5 });
  const porTramo = {}, porCarr = {};
  const capaCarr = L.geoJSON(carr, { renderer, style: f => estiloIndice(f.properties),
    onEachFeature: (f, l) => { porCarr[f.properties.carretera] = l; l.bindPopup(popupCarretera(f.properties)); } });
  const capaTramos = L.geoJSON(tramos, { renderer, style: f => estiloIndice(f.properties),
    onEachFeature: (f, l) => { porTramo[f.properties.id] = l; l.bindPopup(() => popupTramo(f.properties)); } });
  // una sola capa en el control: muestra carreteras o tramos según el zoom
  const capa = L.layerGroup();
  const modo = document.getElementById("x-modo");
  const actualizar = () => {
    const tramosVisibles = map.getZoom() >= ZOOM_TRAMOS;
    const quitar = tramosVisibles ? capaCarr : capaTramos, poner = tramosVisibles ? capaTramos : capaCarr;
    if (capa.hasLayer(quitar)) capa.removeLayer(quitar);
    if (!capa.hasLayer(poner)) capa.addLayer(poner);
    modo.innerHTML = tramosVisibles ? "Viendo el índice <b>de cada tramo de 1 km</b>. Aleja el mapa para verlo por carretera."
                                    : "Viendo el índice <b>por carretera</b> (media de sus tramos). Acerca el mapa para ver cada tramo de 1 km.";
  };
  map.on("zoomend", actualizar);
  actualizar();

  vistas.indice = {
    todas: [capa], visibles: [capa],
    control: L.control.layers(null, { "Índice de necesidad de intervención (INIE)": capa }, { collapsed: innerWidth < 800 }),
    leyenda: leyenda(`Prioridad de intervención<div style="margin-top:4px">
      ${PRIORIDAD.map(([n, c]) => `<span class="sw" style="background:${c}"></span>${n}`).join("<br>")}
      <br><span class="sw dash"></span>Sin índice (faltan datos)</div>
      <div class="note" style="margin-top:4px">Por carretera; desde zoom ${ZOOM_TRAMOS}, por tramo</div>`),
  };
  recordarVisibles("indice");

  // panel lateral
  document.getElementById("x-con").textContent = `${int(res.con_indice)} / ${int(res.tramos)}`;
  document.getElementById("x-alta").textContent = int(res.alta_o_mas);
  document.getElementById("x-medio").textContent = dec(res.inie_medio);
  document.getElementById("x-max").textContent = dec(res.inie_max);
  // rankings: sin animación, para que el cambio de capa por zoom ocurra antes de abrir la ventana
  const ranking = (id, filas, etiqueta, ir) => {
    const top = filas[0]?.inie || 1, el = document.getElementById(id);
    el.innerHTML = filas.map((r, i) => `
      <li data-i="${i}" tabindex="0"><div class="row"><span class="name">${r.nombre}</span><span class="val">${dec(r.inie)}</span></div>
      <div class="note">${etiqueta(r)}</div><div class="bar"><i style="width:${(r.inie / top * 100).toFixed(1)}%"></i></div></li>`).join("");
    el.querySelectorAll("li").forEach(li => li.onclick = li.onkeydown = e => {
      if (e.type === "keydown" && e.key !== "Enter") return;
      ir(filas[+li.dataset.i]);
    });
  };
  ranking("x-rank-tramos", res.ranking_tramos, r => r.municipio, r => {
    const l = porTramo[r.id]; if (!l) return;
    map.fitBounds(l.getBounds().pad(1.5), { maxZoom: 14, animate: false });
    if (map.getZoom() < ZOOM_TRAMOS) map.setZoom(ZOOM_TRAMOS, { animate: false });
    if (map.hasLayer(l)) l.openPopup();
  });
  ranking("x-rank-carr", res.ranking_carreteras, r => `${r.n_con_indice} de ${r.n_tramos} tramos con índice`, r => {
    const l = porCarr[r.nombre]; if (!l) return;
    map.fitBounds(l.getBounds().pad(.2), { maxZoom: ZOOM_TRAMOS - 1, animate: false });
    if (map.hasLayer(l)) l.openPopup();
  });
  document.getElementById("x-prio").innerHTML = `<tr><th>Prioridad</th><th>INIE</th><th class="n">Tramos</th><th class="n">km</th></tr>` +
    res.por_prioridad.map((r, i) => `<tr><td><span class="sw" style="background:${prio[r.prioridad].c}"></span>${r.prioridad}</td>
      <td>${i === 0 ? `≥ ${r.desde}` : `${r.desde} – ${res.por_prioridad[i - 1].desde}`}</td>
      <td class="n">${int(r.tramos)}</td><td class="n">${int(r.km)}</td></tr>`).join("");
  document.getElementById("x-calidad").innerHTML = `<tr><th>Estado del dato</th><th class="n">Tramos</th></tr>` +
    res.calidad.map(r => `<tr><td>${r.motivo}</td><td class="n">${int(r.tramos)}</td></tr>`).join("");
  document.getElementById("x-formulas").innerHTML =
    `S_A = 100 · min(1, R / ${dec(res.p95.tasa)})<br>S_T = 100 · min(1, IMD / ${int(res.p95.imd)})<br>` +
    `S_I = 100 · (1 − min(1, inversión / ${int(res.p95.inversion)} €))`;
})
.catch(e => { document.getElementById("x-rank-tramos").innerHTML = `<li>No se pudo cargar el índice: ${e.message}</li>`; });
