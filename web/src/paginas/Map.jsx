import { useEffect, useState } from "react";
import { GeoJSON, MapContainer, TileLayer } from "react-leaflet";
import "leaflet/dist/leaflet.css";
import { getCeldas, getMeta, getResumenZonas, getZonas } from "../api/rutas";
import AvisoDatos from "../componentes/AvisoDatos";
import TipoDato from "../componentes/TipoDato";
import { NIVELES, fechaCorta, nombreMes, redondear } from "../utiles";
import { leerZonas, guardarZonas } from "../suscripciones";

const CENTRO_URUGUAY = [-32.6, -55.9];
const DIAS_CELDAS = 7;

// resta días a una fecha "AAAA-MM-DD"
function restarDias(fecha, dias) {
  const d = new Date(fecha + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() - dias);
  return d.toISOString().slice(0, 10);
}

export default function Mapa() {
  const [zonas, setZonas] = useState(null);
  const [mes, setMes] = useState("");
  const [ultimoDia, setUltimoDia] = useState("");
  const [resumen, setResumen] = useState({ mes: "", datos: [] });  // se guarda con su mes para redibujar al llegar
  const [celdas, setCeldas] = useState(null);
  const [verCeldas, setVerCeldas] = useState(true);
  const [error, setError] = useState(null);
  const [seguidas, setSeguidas] = useState(leerZonas);

  // seguir o dejar de seguir un departamento
  function alternar(id) {
    const nuevas = seguidas.includes(id) ? seguidas.filter((z) => z !== id) : [...seguidas, id];
    setSeguidas(nuevas);
    guardarZonas(nuevas);
  }
  // límites de los departamentos y último mes con datos
  useEffect(() => {
    Promise.all([getZonas(), getMeta()])
      .then(([geojson, meta]) => {
        setZonas(geojson);
        setUltimoDia(meta.data.to);
        setMes(meta.data.to.slice(0, 7));
      })
      .catch((e) => setError(e.message));
  }, []);

  // cada departamento en el mes elegido
  useEffect(() => {
    if (!mes) return;
    getResumenZonas(mes).then((r) => setResumen({ mes, datos: r.data })).catch((e) => setError(e.message));
  }, [mes]);

  // celdas activas de la última semana con datos
  useEffect(() => {
    if (!ultimoDia) return;
    getCeldas(restarDias(ultimoDia, DIAS_CELDAS - 1), ultimoDia).then((r) => setCeldas(r.data)).catch(() => setCeldas(null));
  }, [ultimoDia]);

  const porZona = Object.fromEntries(resumen.datos.map((z) => [z.zone, z]));
  const total = porZona.total;
  const ranking = resumen.datos.filter((z) => z.zone !== "total").sort((a, b) => (b.ratio ?? 0) - (a.ratio ?? 0));

  function estilo(feature) {
    const z = porZona[feature.properties.id];
    const seguida = seguidas.includes(feature.properties.id);
    return { color: "#451e1e", weight: seguida ? 3 : 1, fillOpacity: 0.75, fillColor: z ? NIVELES[z.level].color : "#ddd" };
  }

  function alCrearZona(feature, capa) {
    const z = porZona[feature.properties.id];
    if (!z) return;
    capa.bindTooltip(
      `<strong>${z.name}</strong><br>${redondear(z.index)} celdas con fuego · lo normal: ${redondear(z.median)}<br>${NIVELES[z.level].nombre}`,
    );
  }

  return (
    <section className="contenedor mapa">
      <h1 className="titulo-seccion">Mapa de <span className="rojo">zonas</span></h1>
      <p className="intro">
        Cada departamento comparado con lo que suele pasar en ese mes del año (desde 2001).
        Los cuadraditos son las celdas de 1 km con fuego de la última semana con datos.
      </p>
      <AvisoDatos />

      <div className="controles">
        <label className="selector">
          Mes
          <input type="month" value={mes} max={ultimoDia.slice(0, 7)} min="2001-01" onChange={(e) => setMes(e.target.value)} />
        </label>
        <label className="selector check">
          <input type="checkbox" checked={verCeldas} onChange={(e) => setVerCeldas(e.target.checked)} />
          Focos de la última semana {ultimoDia && `(hasta el ${fechaCorta(ultimoDia)})`}
        </label>
        <TipoDato tipo="derived" />
      </div>

      {error && <p className="error">No se pudieron cargar los datos ({error}).</p>}

      <div className="mapa-y-lista">
        <MapContainer center={CENTRO_URUGUAY} zoom={7} className="mapa-leaflet" scrollWheelZoom={false}>
          <TileLayer
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> &copy; <a href="https://carto.com/">CARTO</a>'
            url="https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png"
          />
          {zonas && resumen.datos.length > 0 && (
            <GeoJSON key={resumen.mes + seguidas.join()} data={zonas} style={estilo} onEachFeature={alCrearZona} />
          )}
          {verCeldas && celdas && (
            <GeoJSON key={`celdas-${ultimoDia}`} data={celdas}
              style={{ color: "#7a2410", weight: 4, fillColor: "#d85225", fillOpacity: 0.9 }} />
          )}
        </MapContainer>

        <div className="lista-zonas">
          <h2>{resumen.mes && nombreMes(resumen.mes)}</h2>
          {total && (
            <p className="total">
              Todo Uruguay: {redondear(total.index)} celdas con fuego (lo normal: {redondear(total.median)}).
              {total.partial && " El mes todavía no terminó: se compara con la parte proporcional."}
            </p>
          )}

          {seguidas.length > 0 && (
            <div className="mis-zonas">
              <h3>Mis zonas</h3>
              {seguidas.filter((id) => porZona[id]).map((id) => {
                const z = porZona[id];
                return (
                  <div className="mi-zona" key={id}>
                    <i style={{ background: NIVELES[z.level].color }}></i>
                    <div>
                      <strong>{z.name}</strong>
                      <span>{NIVELES[z.level].nombre} · {redondear(z.index)} celdas (lo normal: {redondear(z.median)})</span>
                    </div>
                    <button className="seguir" onClick={() => alternar(id)}>Quitar</button>
                  </div>
                );
              })}
            </div>
          )}
          
          <ol>
            {ranking.map((z) => (
              <li key={z.zone}>
                <i style={{ background: NIVELES[z.level].color }}></i>
                <span>{z.name}</span>
                <span className="cifra">{redondear(z.index)} <small>/ {redondear(z.median)}</small></span>
                <button className="seguir" onClick={() => alternar(z.zone)}>
                  {seguidas.includes(z.zone) ? "★" : "☆"}
                </button>
              </li>
            ))}
          </ol>
          <div className="leyenda vertical">
            {Object.entries(NIVELES).map(([clave, n]) => (
              <span key={clave}><i style={{ background: n.color }}></i> {n.nombre}</span>
            ))}
          </div>
        </div>
      </div>
      {celdas && <p className="nota"><TipoDato tipo="observed" /> {celdas.features.length} celdas con fuego del {fechaCorta(restarDias(ultimoDia, DIAS_CELDAS - 1))} al {fechaCorta(ultimoDia)}.</p>}
    </section>
  );
}
