const BASE = import.meta.env.VITE_API_URL + "/v1";

export async function pedir(ruta) {
  const respuesta = await fetch(BASE + ruta);
  if (!respuesta.ok) throw new Error(`Error ${respuesta.status} en ${ruta}`);
  return respuesta.json();
}