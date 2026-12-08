// Común a todas las pestañas: mapa base, carga de datos, cambio de pestaña, leyendas y rankings.
// Se carga primero; los demás ficheros usan sus constantes (eur, int, map, getJSON, vistas, leyenda...).

const eur = v => v == null ? "s/d" : v.toLocaleString("es-ES", { style: "currency", currency: "EUR", maximumFractionDigits: 0 });
const int = v => v == null ? "s/d" : Math.round(v).toLocaleString("es-ES");
const map = L.map("map", { preferCanvas: true }).setView([43.05, -8.45], 9);
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { className: "basemap",
  attribution: '&copy; OpenStreetMap · Red viaria &copy; IGN-CNIG', maxZoom: 19 }).addTo(map);
const getJSON = f => fetch("data/" + f).then(r => { if (!r.ok) throw new Error(f + ": " + r.status); return r.json(); });

// Cada pestaña registra sus capas, su control de capas y su leyenda; al cambiar de pestaña se intercambian.
const vistas = {};
let activa = null;
function mostrar(tab) {
  if (!vistas[tab]) return;
  if (activa && vistas[activa]) {
    const v = vistas[activa];  // primero el control: si no, al quitar las capas avisaría y se perdería qué estaba encendido
    v.control.remove(); v.todas.forEach(l => map.removeLayer(l)); v.leyenda.remove();
  }
  const v = vistas[tab];
  v.visibles.forEach(l => l.addTo(map)); v.control.addTo(map); v.leyenda.addTo(map);
  activa = tab;
}
function recordarVisibles(tab) {  // lo que el usuario encienda o apague se mantiene al volver a la pestaña
  map.on("overlayadd overlayremove", e => {
    const v = vistas[tab]; if (activa !== tab || !v) return;
    v.visibles = v.todas.filter(l => map.hasLayer(l));
  });
}
const tabs = [...document.querySelectorAll(".tabs button")];
function elegir(tab, foco) {
  tabs.forEach(b => { const on = b.dataset.tab === tab;
    b.setAttribute("aria-selected", on); b.tabIndex = on ? 0 : -1;
    document.getElementById(b.getAttribute("aria-controls")).hidden = !on; if (on && foco) b.focus(); });
  history.replaceState(null, "", tab === "inversion" ? location.pathname : "#" + tab);
  mostrar(tab);
}
tabs.forEach((b, i) => {
  b.onclick = () => elegir(b.dataset.tab);
  b.onkeydown = e => { if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
    e.preventDefault(); elegir(tabs[(i + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length].dataset.tab, true); } };
});
const leyenda = html => { const c = L.control({ position: "bottomright" });
  c.onAdd = () => { const d = L.DomUtil.create("div", "legend"); d.innerHTML = html; return d; }; return c; };
const rankList = (id, rows, index, n, valor, fmt) => {
  const top = rows[0]?.[valor] || 1, el = document.getElementById(id);
  el.innerHTML = rows.slice(0, n).map(r => `
    <li data-k="${r.nombre}" tabindex="0"><div class="row"><span class="name">${r.nombre}</span><span class="val">${fmt(r[valor])}</span></div>
    <div class="bar"><i style="width:${(r[valor] / top * 100).toFixed(1)}%"></i></div></li>`).join("");
  el.querySelectorAll("li").forEach(li => li.onclick = li.onkeydown = e => {
    if (e.type === "keydown" && e.key !== "Enter") return;
    const ls = index[li.dataset.k]; if (!ls) return;
    map.fitBounds(L.featureGroup(ls).getBounds().pad(0.4), { maxZoom: 13 }); ls[0].openPopup();
  });
};
