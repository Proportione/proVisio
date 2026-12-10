// Pantalla de las tres webs: pinta /api/web. No calcula nada: cada cifra viene del
// board y cada frase, del brazo R con su cita.
const NOMBRE = { valor: "valor", traza: "traza", na_estructural: "N/A estructural",
  no_disponible: "no disponible", no_medido: "no medido" };
const KPI = [["visibilidad", "Visibilidad orgánica · K4"], ["contacto", "Señales de contacto · K1"],
  ["servicios", "Interés por servicio"], ["paises", "Demanda por país"]];

const el = (tag, cls, txt) => { const n = document.createElement(tag);
  if (cls) n.className = cls; if (txt !== undefined) n.textContent = txt; return n; };
// Punto de millar también con cuatro cifras (toLocaleString no agrupa 9000 en es-ES).
const num = (x) => x === null || x === undefined ? "—"
  : String(Math.round(Number(x))).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
const fecha = (iso) => iso ? new Date(iso).toLocaleString("es-ES",
  { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Europe/Madrid" }) : "—";

function etiqueta(estado, viejo) {
  const s = el("span", "e " + estado, NOMBRE[estado] || estado);
  if (!viejo) return [s];
  return [s, el("span", "e viejo", "último bueno: " + fecha(viejo))];
}

function cifra(id, k) {
  if (!["valor", "traza"].includes(k.estado)) return null;
  if (id === "visibilidad") return num(k.impresiones) + " impr.";
  if (id === "contacto") return num(k.total);
  return null;
}

function columna(sitio, lecturas) {
  const c = el("section", "col");
  c.append(el("h2", null, sitio.dominio));
  const sen = el("div", "senales");
  sen.append(el("span", "tenue", "S1"), ...etiqueta(sitio.s1.estado, sitio.s1.desactualizado && sitio.s1.capturedAt),
             el("span", "tenue", "S2"), ...etiqueta(sitio.s2.estado, sitio.s2.desactualizado && sitio.s2.capturedAt));
  c.append(sen);
  const motivo = sitio.s2.nota || sitio.s2.razon;
  if (motivo) c.append(el("p", "razon", "S2: " + motivo));
  for (const [id, titulo] of KPI) {
    const k = sitio.kpis[id];
    const card = el("div", "kpi");
    const h = el("h3", null, titulo);
    h.append(...etiqueta(k.estado));
    card.append(h);
    const v = cifra(id, k);
    if (v) card.append(el("div", "v", v));
    const a = lecturas.find((x) => x.sitio === sitio.id && x.kpi === id);
    if (a) {
      card.append(el("p", "txt", a.texto));
      const ci = el("div", "cita");
      for (const t of a.citas) ci.append(el("code", null, t));
      card.append(ci);
    }
    c.append(card);
  }
  if (sitio.tiendas) {
    const card = el("div", "kpi");
    card.append(el("h3", null, "Apps · ficha pública"));
    const t = el("table", "tiendas");
    t.innerHTML = "<tr><th>Tienda</th><th>Nota</th><th>Valoraciones</th><th>Versión</th></tr>";
    for (const [id, nombre] of [["app_store", "App Store"], ["google_play", "Google Play"]]) {
      const x = sitio.tiendas[id]; if (!x) continue;
      const tr = el("tr");
      tr.append(el("td", null, nombre));
      if (x.estado === "no_disponible") { const td = el("td"); td.colSpan = 3; td.append(...etiqueta("no_disponible")); tr.append(td); }
      else {
        const nota = el("td"); x.nota.estado === "valor" ? nota.textContent = x.nota.valor.toLocaleString("es-ES")
          : nota.append(el("span", "e na_estructural", "sin valoraciones"));
        tr.append(nota, el("td", null, num(x.valoraciones)), el("td", null, x.version || "—"));
      }
      t.append(tr);
    }
    card.append(t);
    c.append(card);
  }
  return c;
}

async function pinta() {
  const webs = document.getElementById("webs"), aviso = document.getElementById("aviso");
  let r, b;
  try { r = await fetch("/api/web", { cache: "no-store" }); b = await r.json(); }
  catch (e) { webs.replaceChildren(el("p", "tenue", "No se pudo leer el board.")); return; }
  if (!r.ok) {
    aviso.hidden = false;
    aviso.replaceChildren(el("div", "caja", b.error === "g3"
      ? "Bloqueado por G3: la salida contiene términos de la lista roja o la lista no se puede verificar."
      : "Sin snapshot legible: " + (b.detalle || b.error)));
    webs.replaceChildren();
    return;
  }
  const meta = document.getElementById("meta");
  meta.replaceChildren(el("span", "pill", "capturado " + fecha(b.capturedAt)),
    el("span", "pill", b.ventana.inicio + " → " + b.ventana.fin));
  if (b.frescura && b.frescura.desactualizado) {
    aviso.hidden = false;
    aviso.replaceChildren(el("div", "caja", "Desactualizado: el snapshot es de " + fecha(b.capturedAt) +
      " (más de " + b.frescura.umbral_horas + " h)."));
  } else aviso.hidden = true;
  webs.replaceChildren(...b.sitios.map((s) => columna(s, b.lecturas)));
}
pinta();
