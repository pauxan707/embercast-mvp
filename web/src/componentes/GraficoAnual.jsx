// gráfico de barras por año: el índice armonizado (con su banda de incertidumbre) y, como línea, lo que daría
// sin armonizar (el sensor que había en cada época: MODIS hasta 2011, VIIRS desde 2012).
// la línea muestra el salto falso de 2012 que la armonización corrige
const ANCHO = 900;
const ALTO = 300;
const MARGEN = { arriba: 16, derecha: 12, abajo: 28, izquierda: 48 };

const sinArmonizar = (a) => (a.period < "2012" ? a.modis_cells : a.viirs_cells);

export default function GraficoAnual({ anios }) {
  if (!anios.length) return null;
  const maximo = Math.max(...anios.map((a) => Math.max(a.index_high, sinArmonizar(a))));
  const ancho = ANCHO - MARGEN.izquierda - MARGEN.derecha;
  const alto = ALTO - MARGEN.arriba - MARGEN.abajo;
  const paso = ancho / anios.length;
  const x = (i) => MARGEN.izquierda + i * paso;
  const y = (valor) => MARGEN.arriba + alto - (valor / maximo) * alto;
  const lineas = [0, 0.25, 0.5, 0.75, 1].map((f) => Math.round(maximo * f));
  const crudo = anios.map((a, i) => `${x(i) + paso / 2},${y(sinArmonizar(a))}`).join(" ");

  return (
    <svg className="grafico" viewBox={`0 0 ${ANCHO} ${ALTO}`} role="img"
      aria-label="Índice armonizado por año frente a la serie sin armonizar">
      {lineas.map((v) => (
        <g key={v}>
          <line x1={MARGEN.izquierda} x2={ANCHO - MARGEN.derecha} y1={y(v)} y2={y(v)} className="grilla-linea" />
          <text x={MARGEN.izquierda - 6} y={y(v) + 4} textAnchor="end" className="eje">{v.toLocaleString("es-UY")}</text>
        </g>
      ))}
      {anios.map((a, i) => {
        const calibrado = a.period < "2012";  // barra clara: años que vienen de MODIS calibrado
        const conBanda = a.index_high - a.index_low > 0.5;
        return (
          <g key={a.period}>
            <title>{`${a.period}: ${Math.round(a.index)} celdas equivalentes${conBanda ? ` (entre ${Math.round(a.index_low)} y ${Math.round(a.index_high)})` : ""}`}</title>
            <rect x={x(i) + 2} width={paso - 4} y={y(a.index)} height={y(0) - y(a.index)}
              className={calibrado ? "barra calibrada" : "barra"} />
            {conBanda && (
              <line x1={x(i) + paso / 2} x2={x(i) + paso / 2} y1={y(a.index_low)} y2={y(a.index_high)} className="banda" />
            )}
            {(i % 5 === 0 || i === anios.length - 1) && (
              <text x={x(i) + paso / 2} y={ALTO - 8} textAnchor="middle" className="eje">{a.period}</text>
            )}
          </g>
        );
      })}
      <polyline points={crudo} className="linea-modis" />
    </svg>
  );
}
