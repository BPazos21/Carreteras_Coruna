// ======================= INCIDENCIAS =======================
const GRAVEDAD = { Mortal: { c: "#b91c1c", r: 7 }, Grave: { c: "#f97316", r: 5.5 }, Leve: { c: "#facc15", r: 4 } };
const COLOR_OBRA = "#2563eb";
const MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"];
const km = v => v == null ? "s/d" : v.toLocaleString("es-ES", { maximumFractionDigits: 3 });
const txt = v => v == null || v === "" ? "s/d" : v;

const popupAccidente = p => `<div style="max-width:300px">
  <div style="font-weight:600;margin-bottom:4px"><span class="punto" style="background:${GRAVEDAD[p.gravedad].c}"></span>Accidente ${p.gravedad.toLowerCase()} · ${p.carretera} km ${km(p.km)}</div>
  ${MESES[p.mes - 1]} de ${p.anio} · ${txt(p.dia_semana)}${p.hora != null ? ` · ${p.hora}:00 h` : ""}<br>
  ${p.municipio ? `Municipio: ${p.municipio}<br>` : ""}
  Tipo: ${txt(p.tipo_accidente)}<br>
  Víctimas (30 días): <b>${p.fallecidos}</b> fallecidos · <b>${p.heridos_graves}</b> heridos graves · <b>${p.heridos_leves}</b> leves<br>
  Vehículos implicados: ${txt(p.vehiculos)}<br>
  <span class="note">DGT, accidentes con víctimas · nº ${p.id_dgt} de ${p.anio} · posición estimada por el punto kilométrico</span></div>`;
const popupObra = p => `<div style="max-width:280px">
  <div style="font-weight:600;margin-bottom:4px"><span class="punto" style="background:${COLOR_OBRA}"></span>Obras · ${p.carretera}</div>
  PK ${km(p.pk_desde)} → ${km(p.pk_hasta)}<br>
  ${txt(p.municipio_desde)} → ${txt(p.municipio_hasta)}<br>
  Del ${txt(p.inicio)} al ${txt(p.fin)}<br>
  <span class="note">DGT DATEX II · obra activa el 18/11/2026</span></div>`;

const cargaIncidencias = Promise.all(["incidencias_resumen.json", "incidencias.geojson"].map(getJSON))
.then(([res, inc]) => {
  const renderer = L.canvas({ padding: .5 });
  const accs = inc.features.filter(f => f.properties.tipo === "Accidente");   // vienen ordenados: leves, graves, mortales
  const capas = { Leve: L.layerGroup(), Grave: L.layerGroup(), Mortal: L.layerGroup() };
  const obrasLayer = L.layerGroup(inc.features.filter(f => f.properties.tipo === "Obras").map(f =>
    L.circleMarker([f.geometry.coordinates[1], f.geometry.coordinates[0]], { renderer, radius: 7, color: "#fff", weight: 2,
      fillColor: COLOR_OBRA, fillOpacity: 1 }).bindPopup(popupObra(f.properties))));
  const n = { Leve: 0, Grave: 0, Mortal: 0 };
  accs.forEach(f => n[f.properties.gravedad]++);

  vistas.incidencias = {
    todas: [capas.Leve, capas.Grave, capas.Mortal, obrasLayer],
    visibles: [capas.Leve, capas.Grave, capas.Mortal, obrasLayer],
    control: L.control.layers(null, {
      [`Accidentes mortales (${int(n.Mortal)})`]: capas.Mortal,
      [`Accidentes con heridos graves (${int(n.Grave)})`]: capas.Grave,
      [`Accidentes con heridos leves (${int(n.Leve)})`]: capas.Leve,
      [`Obras activas DGT (${obrasLayer.getLayers().length})`]: obrasLayer,
    }, { collapsed: innerWidth < 800 }),
    leyenda: leyenda(`Incidencias<div style="margin-top:4px">
      ${Object.entries(GRAVEDAD).map(([g, s]) => `<span class="punto" style="background:${s.c};width:${s.r * 2}px;height:${s.r * 2}px"></span>Accidente ${g.toLowerCase()}`).join("<br>")}
      <br><span class="punto" style="background:${COLOR_OBRA};border-color:#fff"></span>Obras activas (DGT)</div>`),
  };
  recordarVisibles("incidencias");

  // pinta los accidentes del año elegido y rehace el ranking y los indicadores
  const porAnio = Object.fromEntries(res.por_anio.map(r => [r.anio, r]));
  const pintar = anio => {
    Object.values(capas).forEach(g => g.clearLayers());
    const byRoad = {}, cuenta = {};
    accs.forEach(f => { const p = f.properties;
      if (anio !== "todos" && p.anio !== anio) return;
      const s = GRAVEDAD[p.gravedad];
      const m = L.circleMarker([f.geometry.coordinates[1], f.geometry.coordinates[0]], { renderer, radius: s.r, color: "#1d2124",
        weight: 1, fillColor: s.c, fillOpacity: .9 }).bindPopup(() => popupAccidente(p));
      capas[p.gravedad].addLayer(m);
      (byRoad[p.carretera] ||= []).push(m);
      const c = cuenta[p.carretera] ||= { nombre: p.carretera, accidentes: 0 }; c.accidentes++;
    });
    obrasLayer.eachLayer(l => map.hasLayer(l) && l.bringToFront());   // las obras, siempre encima
    const tot = anio === "todos" ? res : porAnio[anio];
    document.getElementById("i-sit").textContent = int(Object.values(cuenta).reduce((s, c) => s + c.accidentes, 0));
    document.getElementById("i-tot").textContent = int(tot.accidentes);
    document.getElementById("i-fal").textContent = int(tot.fallecidos);
    document.getElementById("i-hg").textContent = int(tot.heridos_graves);
    rankList("i-rank", Object.values(cuenta).sort((a, b) => b.accidentes - a.accidentes), byRoad, 25, "accidentes", v => int(v) + " accidentes");
  };
  const botones = document.getElementById("i-anios");
  botones.innerHTML = ["todos", ...res.por_anio.map(r => r.anio)].map(a =>
    `<button type="button" data-anio="${a}" aria-pressed="${a === "todos"}">${a === "todos" ? `Todos (${res.desde}–${res.hasta})` : a}</button>`).join("");
  botones.querySelectorAll("button").forEach(b => b.onclick = () => {
    botones.querySelectorAll("button").forEach(x => x.setAttribute("aria-pressed", x === b));
    pintar(b.dataset.anio === "todos" ? "todos" : +b.dataset.anio);
  });
  pintar("todos");

  // panel lateral (cifras fijas)
  document.getElementById("i-sub").textContent =
    `Provincia de A Coruña · accidentes con víctimas (${res.desde}–${res.hasta}) y obras activas de la DGT`;
  document.getElementById("i-obr").textContent = int(res.obras);
  document.getElementById("i-anio").innerHTML = `<tr><th>Año</th><th class="n">Accidentes</th><th class="n">En el mapa</th><th class="n">Fallecidos</th></tr>` +
    res.por_anio.map(r => `<tr><td>${r.anio}</td><td class="n">${int(r.accidentes)}</td><td class="n">${int(r.situados)}</td><td class="n">${int(r.fallecidos)}</td></tr>`).join("");
  document.getElementById("i-tipo").innerHTML = `<tr><th>Tipo (accidentes en el mapa)</th><th class="n">Nº</th></tr>` +
    res.por_tipo.map(r => `<tr><td>${txt(r.tipo)}</td><td class="n">${int(r.n)}</td></tr>`).join("");
  document.getElementById("i-sinsit").innerHTML = `<tr><th>Motivo</th><th class="n">Accidentes</th></tr>` +
    res.sin_situar.map(r => `<tr><td>${r.motivo}</td><td class="n">${int(r.n)}</td></tr>`).join("");
})
.catch(e => { document.getElementById("i-rank").innerHTML = `<li>No se pudieron cargar las incidencias: ${e.message}</li>`; });
