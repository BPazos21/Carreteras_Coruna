// ======================= PREDICCIÓN DE INVERSIÓN =======================
// diferencia = estimada − registrada (€ por tramo): rojo = falta, azul = sobra
const COLORES_DIF = ["#2166ac", "#67a9cf", "#d1e5f0", "#bdbdbd", "#fddbc7", "#ef8a62", "#b2182b"];
const COLORES_EST = ["#f2f0f7", "#cbc9e2", "#9e9ac8", "#756bb1", "#54278f"];   // inversión estimada (morado: dinero, no riesgo)
const signo = v => (v > 0 ? "+" : v < 0 ? "−" : "") + eur(Math.abs(v));
const clase = (v, cortes) => cortes.filter(c => v >= c).length;
const NOMBRES_VAR = { accidentes_mortales: "accidentes mortales", accidentes_graves: "accidentes graves",
  accidentes_leves: "accidentes leves", trafico_imd: "IMD (veh/día)", accidentalidad_ponderada: "accidentalidad ponderada",
  tasa_accidentalidad: "tasa por 10⁸ veh·km" };

const popupPrediccion = p => `<div style="max-width:320px">
  <div style="font-weight:600;margin-bottom:4px">${p.carretera} · tramo ${p.n}${p.municipio ? ` · ${p.municipio}` : ""}</div>
  <table class="cob" style="margin:4px 0">
    <tr><td>Accidentes mortales / graves / leves</td><td class="n">${p.mortales} / ${p.graves} / ${p.leves}</td></tr>
    <tr><td>Tráfico medio diario (IMD)</td><td class="n">${int(p.imd)} veh/día</td></tr>
    <tr><td>Accidentalidad ponderada</td><td class="n">${int(p.ponderada)}</td></tr>
    <tr><td>Tasa por 10⁸ veh·km</td><td class="n">${dec(p.tasa)}</td></tr>
    <tr><td>Inversión registrada en su carretera</td><td class="n">${p.historica == null ? "importe no publicado" : eur(p.historica)}</td></tr>
    <tr><td><b>Inversión estimada por el modelo</b></td><td class="n"><b>${eur(p.estimada)}</b></td></tr>
    <tr><td>Diferencia (estimada − registrada)</td><td class="n"><b style="color:${p.diferencia > 0 ? "#b2182b" : p.diferencia < 0 ? "#2166ac" : "inherit"}">${p.diferencia == null ? "s/d" : signo(p.diferencia)}</b></td></tr>
  </table>
  ${p.diferencia == null ? "" : p.diferencia > 0 ? "El modelo espera <b>más</b> inversión de la registrada (falta)." : "Hay <b>más</b> inversión de la que espera el modelo (sobra)."}<br>
  <span class="note">Intervalo del 80 %: ${eur(p.inf)} – ${eur(p.sup)} · fiabilidad ${p.fiabilidad}<br>
  ${p.total != null && p.total !== p.historica ? `Con las obras municipales repartidas por concello, el tramo suma ${eur(p.total)} (no se usan en el modelo).<br>` : ""}
  ${p.km < 1 ? `Tramo de ${dec(p.km, 2)} km: ${eur(p.estimada_km)}/km. ` : ""}Inversión histórica esperada, no necesidad técnica.</span></div>`;

const cargaPrediccion = Promise.all(["prediccion_resumen.json", "prediccion_heat.json", "prediccion_tramos.geojson"].map(getJSON))
.then(([res, heat, tramos]) => {
  if (!res.disponible) throw new Error("el modelo aún no está entrenado (ver el registro de app)");
  const renderer = L.canvas({ padding: .5 });
  const calor = (pts, gradient) => {   // se satura en el percentil 99 para que un solo tramo no apague el resto
    const ws = pts.map(h => h[2]).sort((a, b) => a - b), tope = ws[Math.floor(ws.length * .99)] || 1;
    return L.heatLayer(pts.map(h => [h[0], h[1], Math.min(1, Math.sqrt(h[2] / tope))]),
      { radius: 16, blur: 20, maxZoom: 14, minOpacity: .3, gradient });
  };
  const calorFalta = calor(heat.falta, { .2: "#fee0d2", .5: "#fc9272", .8: "#de2d26", 1: "#a50f15" });
  const calorSobra = calor(heat.sobra, { .2: "#deebf7", .5: "#9ecae1", .8: "#3182bd", 1: "#08519c" });
  const cortes = res.cortes_diferencia, q = res.cuantiles_estimada;
  const porTramo = {};
  const capaDif = L.geoJSON(tramos, { renderer,
    style: f => { const d = f.properties.diferencia;
      return d == null ? { color: "#9ca3af", weight: 1.2, opacity: .7, dashArray: "4 4" }
                       : { color: COLORES_DIF[clase(d, cortes)], weight: Math.abs(d) >= 5000 ? 4 : 2.5, opacity: .9 }; },
    onEachFeature: (f, l) => { porTramo[f.properties.id] = l; l.bindPopup(() => popupPrediccion(f.properties)); } });
  const capaEst = L.geoJSON(tramos, { renderer,
    style: f => ({ color: COLORES_EST[clase(f.properties.estimada_km, q)], weight: 3, opacity: .9 }),
    onEachFeature: (f, l) => l.bindPopup(() => popupPrediccion(f.properties)) });

  const k = v => (Math.abs(v) / 1000).toLocaleString("es-ES") + " k€";   // cortes simétricos: [-c3, -c2, -c1, c1, c2, c3]
  const tramosDif = [`Sobran más de ${k(cortes[0])}`, `Sobran ${k(cortes[1])} – ${k(cortes[0])}`, `Sobran ${k(cortes[2])} – ${k(cortes[1])}`,
    `Equilibrado (± ${k(cortes[3])})`, `Faltan ${k(cortes[3])} – ${k(cortes[4])}`, `Faltan ${k(cortes[4])} – ${k(cortes[5])}`, `Faltan más de ${k(cortes[5])}`];
  vistas.prediccion = {
    todas: [calorFalta, calorSobra, capaDif, capaEst], visibles: [calorFalta, calorSobra, capaDif],
    control: L.control.layers(null, {
      "Mapa de calor: falta inversión (rojo)": calorFalta,
      "Mapa de calor: sobra inversión (azul)": calorSobra,
      "Tramos: estimada − registrada": capaDif,
      "Tramos: inversión estimada por el modelo (€/km)": capaEst,
    }, { collapsed: innerWidth < 800 }),
    leyenda: leyenda(`<b>Color = inversión estimada − registrada</b><br><span class="note">dinero, no riesgo</span>
      <div style="margin-top:4px">${COLORES_DIF.slice().reverse().map((c, i) => `<span class="sw" style="background:${c}"></span>${tramosDif[6 - i]}`).join("<br>")}
      <br><span class="sw dash"></span>Sin comparación (importe no publicado)</div>
      <div style="margin-top:6px">Capa morada: inversión estimada (€/km)<br>${COLORES_EST.map((c, i) =>
        `<span class="sw" style="background:${c}"></span>${i === 0 ? `< ${int(q[0])}` : i === 4 ? `≥ ${int(q[3])}` : `${int(q[i - 1])} – ${int(q[i])}`} €`).join("<br>")}</div>`),
  };
  recordarVisibles("prediccion");

  // panel lateral
  document.getElementById("p-modelo").textContent = res.modelo.replace("_", " · ");
  document.getElementById("p-r2").textContent = dec(res.r2, 2);
  document.getElementById("p-mae").textContent = eur(res.mae);
  document.getElementById("p-rmse").textContent = eur(res.rmse);
  document.getElementById("p-falta").textContent = int(res.falta);
  document.getElementById("p-sobra").textContent = int(res.sobra);
  if (res.avisos.length) document.getElementById("p-aviso").insertAdjacentHTML("beforeend",
    `<ul>${res.avisos.map(a => `<li>${a}</li>`).join("")}</ul>`);
  const ir = r => { const l = porTramo[r.id]; if (!l) return;
    map.fitBounds(l.getBounds().pad(1.5), { maxZoom: 14, animate: false }); if (map.hasLayer(l)) l.openPopup(); };
  const ranking = (id, filas, fmt) => {
    const top = Math.abs(filas[0]?.valor) || 1, el = document.getElementById(id);
    el.innerHTML = filas.map((r, i) => `<li data-i="${i}" tabindex="0"><div class="row"><span class="name">${r.nombre}</span>
      <span class="val">${fmt(r.valor)}</span></div><div class="note">${r.municipio}</div>
      <div class="bar"><i style="width:${(Math.abs(r.valor) / top * 100).toFixed(1)}%"></i></div></li>`).join("");
    el.querySelectorAll("li").forEach(li => li.onclick = li.onkeydown = e => {
      if (e.type === "keydown" && e.key !== "Enter") return; ir(filas[+li.dataset.i]); });
  };
  ranking("p-rank-falta", res.ranking_falta.filter(r => r.valor > 0).slice(0, 10), signo);
  ranking("p-rank-sobra", res.ranking_sobra.filter(r => r.valor < 0).slice(0, 10), signo);
  ranking("p-rank-est", res.ranking_estimada.slice(0, 10), v => eur(v) + "/km");
  const ref = res.candidatos.find(c => c.nombre === "referencia_media");
  document.getElementById("p-eval-nota").innerHTML = `${int(res.n_total)} tramos de 1 km (${int(res.n_con_inversion)} con inversión registrada).
    Entrenamiento: ${int(res.candidatos[0].n_entrenamiento)} tramos de ${res.carreteras_entrenamiento} carreteras; prueba: ${int(res.candidatos[0].n_prueba)}
    tramos de ${res.carreteras_prueba} carreteras que el modelo no ha visto. Se elige el de menor RMSE en validación cruzada.
    MAPE no se calcula: la mayoría de los tramos tienen inversión 0 y el porcentaje no tendría sentido.
    La referencia es predecir siempre la media: un modelo que no la mejora no aporta información.`;
  document.getElementById("p-eval").innerHTML = `<tr><th>Modelo</th><th class="n">RMSE val. cruzada</th><th class="n">R²</th><th class="n">MAE</th><th class="n">RMSE</th></tr>` +
    res.candidatos.map(c => `<tr class="${c.seleccionado ? "sel" : ""}"><td>${c.nombre === "referencia_media" ? "Referencia (media)" : c.nombre.replace("_", " · ")}${c.seleccionado ? " ✓" : ""}</td>
      <td class="n">${eur(c.cv_rmse_eur)}</td><td class="n">${dec(c.r2, 2)}</td><td class="n">${eur(c.mae_eur)}</td><td class="n">${eur(c.rmse_eur)}</td></tr>`).join("");
  const e = res.ecuacion, vs = res.variables;
  const coef = v => (e[v] >= 0 ? " + " : " − ") + Math.abs(e[v]).toLocaleString("es-ES", { maximumSignificantDigits: 4 }) + " · " + NOMBRES_VAR[v];
  document.getElementById("p-ecuacion").innerHTML = e.forma.startsWith("inversion = exp")
    ? `inversión (€/km) = exp(${dec(e.b0, 3)}${vs.map(coef).join("")})`
    : `inversión (€/km) = ${int(e.b0)}${vs.map(coef).join("<br>&nbsp;&nbsp;")}<br><span class="note">(si sale negativa, 0)</span>`;
  const ef = res.efectos;
  document.getElementById("p-efectos").innerHTML = `<tr><th>Tramo típico (${vs.map(v => `${NOMBRES_VAR[v]} ${int(ef.tramo_tipico[v])}`).join(", ")})</th><th class="n">${eur(ef.prediccion_tipica_eur)}</th></tr>` +
    Object.entries(ef.cambios).map(([k, v]) => `<tr><td>${k}</td><td class="n">${signo(v)}</td></tr>`).join("");
  const negativos = Object.entries(ef.cambios).filter(([k, v]) => /mortal|grave|IMD/.test(k) && v < 0).map(([k]) => k);
  document.getElementById("p-efectos-nota").innerHTML = negativos.length
    ? `<b>Atención:</b> con los datos reales, ${negativos.join(", ")} <b>reduce</b> la predicción. No se ha forzado ninguna relación: la inversión registrada se concentra en carreteras de tráfico medio, y las de más tráfico y más accidentes graves apenas tienen inversión en estas fuentes. Es lo que se ha invertido, no lo que haría falta.`
    : "";
})
.catch(e => { document.getElementById("p-rank-falta").innerHTML = `<li>No se pudo cargar la predicción: ${e.message}</li>`; });
