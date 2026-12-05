import { useEffect, useState } from "react";
import { getRegiones } from "../api/rutas";

// selector de departamento. con conTodo, la primera opción es todo el país (valor "")
export default function SelectorZona({ valor, alCambiar, conTodo = true }) {
  const [zonas, setZonas] = useState([]);

  useEffect(() => {
    getRegiones().then((respuesta) => {
      const lista = respuesta.data[0].zones;
      setZonas(lista);
      if (!conTodo && !valor && lista.length) alCambiar(lista[0].id);
    });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <label className="selector">
      Departamento
      <select value={valor} onChange={(e) => alCambiar(e.target.value)}>
        {conTodo && <option value="">Todo Uruguay</option>}
        {zonas.map((z) => (
          <option key={z.id} value={z.id}>{z.name}</option>
        ))}
      </select>
    </label>
  );
}
