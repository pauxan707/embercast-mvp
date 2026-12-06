import LinkRecurso from "../componentes/LinkRecurso";

const SECCIONES = [
  {
    nombre: "Datos",
    recursos: [
      {
        titulo: "NASA FIRMS",
        descripcion: "Sistema de información de incendios de la NASA: detecciones de fuego activo de MODIS y VIIRS.",
        url: "https://earthdata.nasa.gov/firms",
        texto: "earthdata.nasa.gov/firms",
      },
      {
        titulo: "Descarga del archivo FIRMS",
        descripcion: "Detecciones históricas (más de 7 días) en CSV, SHP o JSON. Requiere Earthdata Login o código por email.",
        url: "https://firms.modaps.eosdis.nasa.gov/download/",
        texto: "firms.modaps.eosdis.nasa.gov/download",
      },
      {
        titulo: "MODIS MCD14ML · Colección 6.1",
        descripcion: "Producto estándar de anomalías térmicas y fuego de MODIS (Terra y Aqua), desde noviembre de 2000.",
        url: "https://doi.org/10.5067/FIRMS/MODIS/MCD14ML",
        texto: "doi.org/10.5067/FIRMS/MODIS/MCD14ML",
      },
      {
        titulo: "VIIRS S-NPP 375 m · VNP14IMGT",
        descripcion: "Producto de fuego activo de VIIRS a 375 m, disponible desde enero de 2012. Ficha y guía de usuario.",
        url: "https://modaps.modaps.eosdis.nasa.gov/services/about/products/viirs-land-c2-nrt/vnp14imgtdl_nrt.html",
        texto: "modaps.eosdis.nasa.gov · ficha VNP14IMGT",
      },
    ],
  },
  {
    nombre: "Herramientas",
    recursos: [
      {
        titulo: "FIRMS Fire Map",
        descripcion: "Mapa interactivo para ver focos de calor recientes en cualquier parte del mundo.",
        url: "https://firms.modaps.eosdis.nasa.gov/map/",
        texto: "firms.modaps.eosdis.nasa.gov/map",
      },
      {
        titulo: "NASA Worldview",
        descripcion: "Imágenes satelitales casi en tiempo real para revisar humo y cicatrices de quema.",
        url: "https://worldview.earthdata.nasa.gov/",
        texto: "worldview.earthdata.nasa.gov",
      },
      {
        titulo: "Earthdata Login",
        descripcion: "Cuenta gratuita de la NASA necesaria para descargar los archivos de datos.",
        url: "https://urs.earthdata.nasa.gov/",
        texto: "urs.earthdata.nasa.gov",
      },
    ],
  },
  {
    nombre: "El desafío",
    recursos: [
      {
        titulo: "NASA Space Apps Challenge",
        descripcion: "Hackatón internacional de la NASA. EmberCast responde al desafío de armonizar los focos de MODIS y VIIRS.",
        url: "https://www.spaceappschallenge.org/",
        texto: "spaceappschallenge.org",
      },
    ],
  },
];

export default function Resources() {
  return (
    <section className="contenedor resources">
      <h1 className="titulo-grande">Resources</h1>
      <p className="intro">
        Todo lo que usamos para construir EmberCast sale de datos abiertos de la NASA. Acá están las fuentes, las
        herramientas para explorarlas y el desafío base del proyecto.
      </p>

      {SECCIONES.map((seccion) => (
        <div className="seccion" key={seccion.nombre}>
          <p className="etiqueta">{seccion.nombre}</p>
          <div className="grilla">
            {seccion.recursos.map((r) => <LinkRecurso key={r.titulo} {...r} />)}
          </div>
        </div>
      ))}
    </section>
  );
}