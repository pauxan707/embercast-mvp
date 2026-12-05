export const MESES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto",
  "Septiembre", "Octubre", "Noviembre", "Diciembre"];
export const MESES_CORTOS = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"];

// "2023-01" -> "Enero 2023"
export function nombreMes(periodo) {
  const [anio, mes] = periodo.split("-");
  return `${MESES[Number(mes) - 1]} ${anio}`;
}

// "2025-12-31" -> "31/12/2025"
export function fechaCorta(fecha) {
  if (!fecha) return "";
  const [anio, mes, dia] = fecha.split("-");
  return `${dia}/${mes}/${anio}`;
}

export const redondear = (valor) => (valor == null ? "-" : Math.round(valor).toLocaleString("es-UY"));

// escala de color del calendario: de papel (sin actividad) a rojo oscuro (mucha actividad)
export const COLORES = ["#f2ede3", "#f8d9a8", "#f2b36b", "#e0722f", "#b9431b", "#7a2410"];

// cortes de la escala a partir de los datos: así los colores se reparten bien en cualquier zona
export function cortesDeColor(valores) {
  const positivos = valores.filter((v) => v > 0).sort((a, b) => a - b);
  if (positivos.length === 0) return [1, 2, 3, 4];
  const cuantil = (q) => positivos[Math.min(positivos.length - 1, Math.floor(q * positivos.length))];
  return [cuantil(0.2), cuantil(0.45), cuantil(0.7), cuantil(0.9)];
}

export function colorPara(valor, cortes) {
  if (!valor) return COLORES[0];
  const i = cortes.findIndex((c) => valor <= c);
  return COLORES[i === -1 ? COLORES.length - 1 : i + 1];
}

// niveles que devuelve la api en /zones/summary
export const NIVELES = {
  low: { nombre: "Debajo de lo normal", color: "#cfe0d4" },
  normal: { nombre: "Normal", color: "#f2e3c0" },
  high: { nombre: "Arriba de lo normal", color: "#e0722f" },
  record: { nombre: "Récord", color: "#7a2410" },
};

// de dónde sale cada valor del índice (campo source de la api)
export const FUENTES = {
  viirs: "VIIRS S-NPP (observado)",
  noaa20_calibrated: "VIIRS NOAA-20 calibrado",
  modis_calibrated: "MODIS calibrado",
  terra_calibrated: "MODIS Terra calibrado",
  mixed: "mezcla de sensores",
};
