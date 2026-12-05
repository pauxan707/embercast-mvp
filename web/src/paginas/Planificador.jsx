import { useEffect } from "react";
import { getRegiones } from "../api/rutas";

export default function Planificador() {
  const [zonas, setZonas] = useState([]);
  const [zona, setZona] = useState("");
  const [resultado, setResultado] = useState(null);
  const [cargando, setCargando] = useState(false);
  const [error, setError] = useState(null);

  //lista para el selector
  useEffect(() =>{
    getRegiones().then((respuesta)=>{
      const lista = respuesta.data[0].zones;
      setZonas(lista);
      setZona(lista[0].id);
    })
  },[]);

  return <h1>About Us</h1>;
}