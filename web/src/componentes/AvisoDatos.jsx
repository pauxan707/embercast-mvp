import { useEffect, useState } from "react";
import { getMeta } from "../api/rutas";
import { fechaCorta } from "../utiles";

// aviso de vigencia: hasta cuándo hay datos y desde cuándo son preliminares (NRT)
export default function AvisoDatos() {
  const [meta, setMeta] = useState(null);

  useEffect(() => {
    getMeta().then((respuesta) => setMeta(respuesta.data)).catch(() => setMeta(null));
  }, []);

  if (!meta) return null;
  return (
    <p className="aviso-datos">
      Datos de NASA FIRMS del {fechaCorta(meta.from)} al {fechaCorta(meta.to)}.
      {meta.preliminary_from && (
        <> Desde el {fechaCorta(meta.preliminary_from)} son preliminares (casi tiempo real) y pueden cambiar un poco.</>
      )}
    </p>
  );
}
