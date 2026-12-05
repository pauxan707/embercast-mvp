import { Link } from "react-router-dom";

export default function CasoDeUso({ numero, titulo, audiencia, descripcion, enlace, destino }) {
  return (
    <article className="caso">
      <p className="numero">{numero}</p>
      <h3>{titulo}</h3>
      <p className="audiencia">{audiencia}</p>
      <p className="descripcion">{descripcion}</p>
      {enlace && <Link className="enlace" to={destino}>{enlace}</Link>}
    </article>
  );
}