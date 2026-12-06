import { pedir } from "./cliente";

const REGION = "uy";

export const getRegiones = ()=> pedir("/regions");

// rango de fechas de los datos y desde cuándo son preliminares
export const getMeta = ()=> pedir(`/regions/${REGION}/meta`);

// límites de los departamentos (geojson)
export const getZonas = ()=> pedir(`/regions/${REGION}/zones`);

// índice armonizado por día, mes o año. zona vacía = todo el país
export function getActividad({ agg = "month", desde, hasta, zona } = {}) {
  const params = new URLSearchParams({ agg });
  if (desde) params.set("from", desde);
  if (hasta) params.set("to", hasta);
  if (zona) params.set("zone", zona);
  return pedir(`/regions/${REGION}/activity?${params}`);
}

// lo normal para cada mes del año (mediana y percentiles) de una zona o de todo el país
export const getClimatologia = (zona)=> pedir(`/regions/${REGION}/climatology${zona ? `?zone=${zona}` : ""}`);

// cada departamento en un mes (AAAA-MM) frente a lo normal
export const getResumenZonas = (mes)=> pedir(`/regions/${REGION}/zones/summary?month=${mes}`);

// lo típico de cada departamento en un mes del año (1 a 12), de menos a más actividad
export const getClimatologiaZonas = (mes)=> pedir(`/regions/${REGION}/zones/climatology?month=${mes}`);

// celdas activas de 1 km entre dos fechas (máximo 31 días)
export const getCeldas = (desde, hasta)=> pedir(`/regions/${REGION}/cells?from=${desde}&to=${hasta}`);

export const getCalibracion = ()=> pedir(`/regions/${REGION}/calibration`);
