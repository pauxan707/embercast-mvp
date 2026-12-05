import { useEffect, useState } from "react";
import { getActividad, getClimatologia } from "../api/rutas";
import AvisoDatos from "../componentes/AvisoDatos";
import GraficoAnual from "../componentes/GraficoAnual";
import SelectorZona from "../componentes/SelectorZona";
import TipoDato from "../componentes/TipoDato";
import { COLORES, FUENTES, MESES, MESES_CORTOS, colorPara, cortesDeColor, nombreMes, redondear } from "../utiles";

// arma el csv con la serie mensual que se está viendo y lo descarga
function descargarCsv(meses, climatologia, zona) {
  const encabezado = "mes,indice,indice_bajo,indice_alto,celdas_modis,celdas_viirs,fuente,mediana_historica";
  const filas = meses.map((m) => {
    const normal = climatologia[Number(m.period.slice(5)) - 1];
    return [m.period, m.index, m.index_low, m.index_high, m.modis_cells, m.viirs_cells, m.source, normal ? normal.median : ""].join(",");
  });
  const archivo = new Blob([[encabezado, ...filas].join("\n")], { type: "text/csv" });
  const enlace = document.createElement("a");
  enlace.href = URL.createObjectURL(archivo);
  enlace.download = `embercast-${zona || "uruguay"}-mensual.csv`;
  enlace.click();
  URL.revokeObjectURL(enlace.href);
}

export default function Calendario() {
  const [zona, setZona] = useState("");
  // los datos se guardan junto con la zona que se pidió: mientras no coincidan, está cargando
  const [datos, setDatos] = useState(null);
  const [falla, setFalla] = useState(null);

  useEffect(() => {
    Promise.all([getActividad({ agg: "month", zona }), getActividad({ agg: "year", zona }), getClimatologia(zona)])
      .then(([mensual, anual, clima]) => setDatos({
        zona,
        meses: mensual.data,
        anios: anual.data.filter((a) => a.period >= "2001"),  // 2000 solo tiene nov-dic
        climatologia: clima.data,
        tipo: mensual.meta.kind,
      }))
      .catch((e) => setFalla({ zona, mensaje: e.message }));
  }, [zona]);

  const error = falla && falla.zona === zona ? falla.mensaje : null;
  const cargando = !error && (!datos || datos.zona !== zona);
  const { meses = [], anios = [], climatologia = [], tipo = null } = datos || {};

  const porPeriodo = Object.fromEntries(meses.map((m) => [m.period, m]));
  const listaAnios = [...new Set(meses.map((m) => m.period.slice(0, 4)))].filter((a) => a >= "2001").reverse();
  const cortes = cortesDeColor(meses.map((m) => m.index));
  const ultimo = meses[meses.length - 1];
  const normalUltimo = ultimo && climatologia[Number(ultimo.period.slice(5)) - 1];

  return (
    <section className="contenedor calendario">
      <h1 className="titulo-seccion">Calendario de <span className="rojo">quemas</span></h1>
      <p className="intro">
        Actividad de fuego de cada mes desde 2001, en un solo registro armonizado de MODIS y VIIRS.
        Cada casilla es la cantidad de celdas de 1 km con fuego en el mes, en unidades de VIIRS.
      </p>
      <AvisoDatos />

      <div className="controles">
        <SelectorZona valor={zona} alCambiar={setZona} />
        <button className="boton-chico" disabled={!meses.length} onClick={() => descargarCsv(meses, climatologia, zona)}>
          Descargar CSV
        </button>
        <TipoDato tipo={tipo} />
      </div>

      {error && <p className="error">No se pudieron cargar los datos ({error}).</p>}
      {cargando && <p className="cargando">Cargando…</p>}

      {!cargando && !error && ultimo && normalUltimo && (
        <div className="resumen-mes">
          <span className="etiqueta">Último mes con datos</span>
          <p>
            <strong>{nombreMes(ultimo.period)}</strong>: {redondear(ultimo.index)} celdas con fuego.
            Lo normal para {MESES[Number(ultimo.period.slice(5)) - 1].toLowerCase()} es {redondear(normalUltimo.median)}
            {" "}(la mitad de los años está entre {redondear(normalUltimo.p25)} y {redondear(normalUltimo.p75)}).
          </p>
        </div>
      )}

      {!cargando && !error && (
        <>
          <div className="tabla-calendario">
            <table>
              <thead>
                <tr>
                  <th></th>
                  {MESES_CORTOS.map((m) => <th key={m}>{m}</th>)}
                </tr>
              </thead>
              <tbody>
                {listaAnios.map((anio) => (
                  <tr key={anio}>
                    <th>{anio}</th>
                    {MESES_CORTOS.map((_, i) => {
                      const periodo = `${anio}-${String(i + 1).padStart(2, "0")}`;
                      const m = porPeriodo[periodo];
                      if (!m) return <td key={periodo} className="vacio"></td>;
                      const normal = climatologia[i];
                      const arriba = normal && m.index > normal.p75 && m.index > 0;
                      return (
                        <td key={periodo} className={arriba ? "anomalia" : ""} style={{ background: colorPara(m.index, cortes) }}
                          title={`${nombreMes(periodo)}: ${redondear(m.index)} celdas${normal ? ` · normal ${redondear(normal.median)}` : ""} · ${FUENTES[m.source] || m.source}`}>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="leyenda">
            <span>Menos</span>
            {COLORES.map((c) => <i key={c} style={{ background: c }}></i>)}
            <span>Más actividad</span>
            <span className="leyenda-anomalia"><i className="anomalia"></i> Arriba de lo normal para ese mes</span>
          </div>

          <h2 className="subtitulo">Año por año</h2>
          <p className="intro">
            Las barras son el registro armonizado; las claras (antes de 2012) vienen de MODIS calibrado y llevan su margen
            de error. La línea es lo que daría sin armonizar, usando el sensor que había en cada época (MODIS hasta 2011,
            VIIRS desde 2012): en 2012 parecería que el fuego se duplicó, cuando en realidad cambió el sensor.
            {ultimo && ultimo.period.slice(5) !== "12" && ` El año ${ultimo.period.slice(0, 4)} todavía está incompleto.`}
          </p>
          <GraficoAnual anios={anios} />
          <div className="leyenda">
            <span><i className="muestra-barra"></i> Registro armonizado</span>
            <span><i className="muestra-calibrada"></i> MODIS calibrado (antes de 2012)</span>
            <span><i className="muestra-linea"></i> Sin armonizar (MODIS hasta 2011, VIIRS después)</span>
          </div>
        </>
      )}
    </section>
  );
}
