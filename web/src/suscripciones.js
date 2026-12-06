// zonas que la persona sigue con localstorage
const CLAVE = "embercast-zonas";

export function leerZonas() {
  try {
    return JSON.parse(localStorage.getItem(CLAVE)) ?? [];
  } catch {
    return [];
  }
}

export function guardarZonas(zonas) {
  localStorage.setItem(CLAVE, JSON.stringify(zonas));
}