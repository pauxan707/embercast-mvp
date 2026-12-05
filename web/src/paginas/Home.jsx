import { Link } from "react-router-dom";
import CasoDeUso from "../componentes/CasoDeUso";

const CASOS = [
  {
    numero: "1",
    titulo: "Prevenir",
    audiencia: "COORDINADORES DE EMERGENCIA, BOMBEROS, FORESTALES Y GUARDAPARQUES",
    descripcion: "Ordena tus zonas según cuánta actividad hay frente a lo habitual para la época, y ten brigadas, permisos y avisos listos antes del pico.",
    enlace: "Ver las zonas →",
    destino: "/mapa",
  },
  {
    numero: "2",
    titulo: "Planificar",
    audiencia: "VIAJEROS, ORGANIZADORES DE EVENTOS, OPERACIONES DE CAMPO E INDUSTRIALES",
    descripcion: "Elegí lugar y fechas para un viaje, un evento, una cosecha o una quema controlada. Mira cuánta actividad de fuego suele haber y qué zonas tienen menos.",
    enlace: "Abrir el planificador →",
    destino: "/planificador",
  },
  {
    numero: "3",
    titulo: "Responder y evaluar",
    audiencia: "EQUIPOS DE RESPUESTA, GESTORES DE TIERRAS, ASEGURADORAS, CIENTÍFICOS",
    descripcion: "Compará cada temporada con el registro armonizado de 25 años, celda por celda, y con las detecciones originales de cada satélite.",
    enlace: "Ver el calendario →",
    destino: "/calendario",
  },
];

export default function Home(){
    return(
    <>
        <section className="contenedor inicio">
            <h1 className="titulo-grande">Observa el riesgo antes de que sea un incendio</h1>
            <div className="botones">
                <Link className="boton negro" to="/mapa">Ver mis zonas</Link>
                <Link className="boton naranja" to="/planificador">Planificador</Link>
            </div>
            
        </section>

        <section className="contenedor casos">
        <h2 className="titulo-seccion">Hecho para decidir</h2>
        <div className="tarjetas">
          {CASOS.map((caso) => <CasoDeUso key={caso.numero} {...caso}/>)}
        </div>
      </section>
      
      <section className="contenedor como">
        <h2>¿Cómo funciona?</h2>
        <p>
          Dos sensores satelitales que no se pueden comparar directamente se vuelven un solo registro de 25 años.
          Con él, cada zona se compara con lo que suele pasar en esa época del año.
        </p>
        <Link className="boton naranja" to="/resources">Resources →</Link>
      </section>
    </>
    )
}