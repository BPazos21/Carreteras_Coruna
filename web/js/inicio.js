// Se carga el último: elige la pestaña inicial cuando han llegado sus datos.

// pestaña inicial (#trafico, #incidencias, #indice o #prediccion abren directamente esa pestaña)
const cargas = { inversion: cargaInversion, trafico: cargaTrafico, incidencias: cargaIncidencias, indice: cargaIndice,
  prediccion: cargaPrediccion };
const inicial = cargas[location.hash.slice(1)] ? location.hash.slice(1) : "inversion";
cargas[inicial].then(() => elegir(inicial));
// si se pulsa otra pestaña antes de que carguen sus datos, se muestra en cuanto lleguen
Object.entries(cargas).forEach(([t, p]) =>
  p.then(() => { if (document.getElementById("tab-" + t).getAttribute("aria-selected") === "true" && activa !== t) mostrar(t); }));
