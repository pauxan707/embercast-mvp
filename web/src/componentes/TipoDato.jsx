// etiqueta que distingue el tipo de dato (campo kind del bloque meta de la api)
const TIPOS = {
  observed: { texto: "Dato observado", detalle: "detecciones de NASA FIRMS" },
  derived: { texto: "Dato derivado", detalle: "índice armonizado MODIS + VIIRS" },
  illustrative: { texto: "Ilustrativo", detalle: "no es un dato real" },
};

export default function TipoDato({ tipo }) {
  const t = TIPOS[tipo];
  if (!t) return null;
  return (
    <span className={`tipo-dato ${tipo}`} title={t.detalle}>
      {t.texto} · {t.detalle}
    </span>
  );
}
