import { useEffect, useState } from "react";
import { getClimatologia, getClimatologiaZonas, getRegiones } from "../api/rutas";
import TipoDato from "../componentes/TipoDato";
import { MESES, MESES_CORTOS, redondear } from "../utiles";

const ALTERNATIVAS = 5;
// qué conviene hacer según la actividad y qué tan movido es el mes
const ACTIVIDADES = {
  viaje: {
    nombre: "Viaje",
    tranquilo: "Buen mes para viajar: el fuego no debería ser un problema.",
    intermedio: "Se puede viajar, pero conviene mirar el mapa antes de salir.",
    movido: "Si podés elegir, mirá los departamentos con menos actividad de abajo.",
  },
  evento: {
    nombre: "Evento al aire libre",
    tranquilo: "Buen mes para un evento al aire libre.",
    intermedio: "Se puede hacer, pero tené un plan B por si hay humo cerca.",
    movido: "Riesgo de humo o cortes: considerá otro mes u otro lugar.",
  },
  campo: {
    nombre: "Trabajo en el campo",
    tranquilo: "Mes tranquilo para cosechar o trabajar con maquinaria.",
    intermedio: "Cuidado con chispas de maquinaria en días secos y ventosos.",
    movido: "Mes de mucho fuego: tené agua y cortafuegos preparados.",
  },
  quema: {
    nombre: "Quema controlada",
    tranquilo: "Suele ser el mejor momento para una quema, siempre con permiso.",
    intermedio: "Posible, pero solo con permiso y en días sin viento.",
    movido: "No es buen mes: es cuando más se escapan los fuegos.",
  },
};

// qué tan movido es un mes comparado con los otros meses del año en la misma zona
function veredicto(meses, mes) {
  const orden = [...meses].sort((a, b) => a.median - b.median).map((m) => m.month);
  const puesto = orden.indexOf(mes);  // 0 = el más tranquilo
  if (puesto < 4) return { texto: "Uno de los meses más tranquilos del año", clase: "tranquilo" };
  if (puesto < 8) return { texto: "Un mes de actividad intermedia", clase: "intermedio" };
  return { texto: "Uno de los meses con más actividad del año", clase: "movido" };
}

// barras con la mediana de cada mes y el rango donde cae la mitad de los años
function BarrasMeses({ meses, elegido }) {
  const maximo = Math.max(...meses.map((m) => m.p75), 1);
  return (
    <div className="barras-meses">
      {meses.map((m) => (
        <div key={m.month} className={m.month === elegido ? "mes elegido" : "mes"}
          title={`${MESES[m.month - 1]}: mediana ${redondear(m.median)} (entre ${redondear(m.p25)} y ${redondear(m.p75)})`}>
          <div className="columna">
            <div className="rango" style={{ bottom: `${(m.p25 / maximo) * 100}%`, height: `${((m.p75 - m.p25) / maximo) * 100}%` }}></div>
            <div className="mediana" style={{ bottom: `${(m.median / maximo) * 100}%` }}></div>
          </div>
          <span>{MESES_CORTOS[m.month - 1]}</span>
        </div>
      ))}
    </div>
  );
}

export default function Planificador() {
  const [zonas, setZonas] = useState([]);
  const [zona, setZona] = useState("");
  const [mes, setMes] = useState(new Date().getMonth() + 1);
  const [resultado, setResultado] = useState(null);
  const [error, setError] = useState(null);
  const clave = `${zona}-${mes}`;  // lo que se está pidiendo; el resultado guarda la suya
  const [actividad, setActividad] = useState("viaje");

  //lista para el selector
  useEffect(() =>{
    getRegiones().then((respuesta)=>{
      const lista = respuesta.data[0].zones;
      setZonas(lista);
      setZona(lista[0].id);
    }).catch((e) => setError({ clave: "zonas", mensaje: e.message }));
  },[]);

  //lo típico de la zona en cada mes, y las zonas más tranquilas en el mes elegido
  useEffect(() => {
    if (!zona) return;
    Promise.all([getClimatologia(zona), getClimatologiaZonas(mes)])
      .then(([climaZona, climaMes]) => {
        setResultado({
          clave: `${zona}-${mes}`,
          meses: climaZona.data,
          delMes: climaZona.data.find((m) => m.month === mes),
          alternativas: climaMes.data.filter((z) => z.zone !== zona).slice(0, ALTERNATIVAS),
          tipo: climaZona.meta.kind,
        });
      })
      .catch((e) => setError({ clave: `${zona}-${mes}`, mensaje: e.message }));
  }, [zona, mes]);

  const mensajeError = error && (error.clave === clave || error.clave === "zonas") ? error.mensaje : null;
  const cargando = !mensajeError && (!resultado || resultado.clave !== clave);

  const nombreZona = zonas.find((z) => z.id === zona)?.name;
  const v = resultado && resultado.delMes && veredicto(resultado.meses, mes);

  return (
    <section className="contenedor planificador">
      <h1 className="titulo-seccion"><span className="rojo">Planificador</span></h1>
      <p className="intro">
        ¿Un viaje, un evento, una cosecha o una quema controlada? Elegí dónde y en qué mes, y mirá cuánta actividad de
        fuego suele haber según el registro de los últimos 25 años, y qué departamentos suelen tener menos.
      </p>

      <div className="controles">
        <label className="selector">
          Departamento
          <select value={zona} onChange={(e) => setZona(e.target.value)}>
            {zonas.map((z) => <option key={z.id} value={z.id}>{z.name}</option>)}
          </select>
        </label>
        <label className="selector">
          Mes
          <select value={mes} onChange={(e) => setMes(Number(e.target.value))}>
            {MESES.map((nombre, i) => <option key={nombre} value={i + 1}>{nombre}</option>)}
          </select>
        </label>
        <label className="selector">
          Actividad
          <select value={actividad} onChange={(e) => setActividad(e.target.value)}>
            {Object.entries(ACTIVIDADES).map(([clave, a]) => <option key={clave} value={clave}>{a.nombre}</option>)}
          </select>
        </label>
        {resultado && <TipoDato tipo={resultado.tipo} />}
      </div>

      {mensajeError && <p className="error">No se pudieron cargar los datos ({mensajeError}).</p>}
      {cargando && <p className="cargando">Cargando…</p>}

      {resultado && resultado.delMes && !cargando && (
        <div className="plan">
          <div className={`veredicto ${v.clase}`}>
            <span className="etiqueta">{MESES[mes - 1]} en {nombreZona}</span>
            <h2>{v.texto}</h2>
            <p>
              En un {MESES[mes - 1].toLowerCase()} típico hay {redondear(resultado.delMes.median)} celdas de 1 km con fuego
              en {nombreZona}; la mitad de los años está entre {redondear(resultado.delMes.p25)} y {redondear(resultado.delMes.p75)}.
            </p>
            <p className="consejo">{ACTIVIDADES[actividad].nombre}: {ACTIVIDADES[actividad][v.clase]}</p>
          </div>

          <div>
            <h3>Cómo es cada mes en {nombreZona}</h3>
            <BarrasMeses meses={resultado.meses} elegido={mes} />
            <p className="nota">La línea es la mediana; la franja, donde cae la mitad de los años.</p>
          </div>

          <div>
            <h3>Departamentos con menos actividad en {MESES[mes - 1].toLowerCase()}</h3>
            <ol className="alternativas">
              {resultado.alternativas.map((z) => (
                <li key={z.zone}>
                  <button onClick={() => setZona(z.zone)}>{z.name}</button>
                  <span>{redondear(z.median)} celdas en un mes típico</span>
                </li>
              ))}
            </ol>
          </div>
        </div>
      )}
      <p className="nota">
        Es el comportamiento histórico, no un pronóstico: no tiene en cuenta el clima de los próximos días.
      </p>
    </section>
  );
}
