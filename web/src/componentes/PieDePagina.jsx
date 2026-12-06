const API = import.meta.env.VITE_API_URL;

export default function PieDePagina(){
    return(
        <footer>
            <div className="pie-texto">
                <div className="contenedor">
                    <p>EmberCast - Reto Informático UCU 2026, sobre el desafío "Harmonization of MODIS and VIIRS Hot Spots"
                    del NASA Space Apps Challenge.
                    <br/>
                    El registro de fuego se construye con el archivo público de NASA FIRMS (MODIS MCD14ML Colección 6.1,
                    VIIRS S-NPP VNP14IMGT y VIIRS NOAA-20 VJ114IMGT), armonizado por nosotros.
                    <br/>
                    No es un sistema de alerta oficial ni reemplaza los avisos de las autoridades. No está avalado por la NASA.
                    </p>
                </div>
            </div>
            <div className="pie-github">
                <a href="https://github.com/pauxan707/embercast-mvp" target="_blank" rel="noreferrer">Código del proyecto en GitHub</a>
                {API && <a href={`${API}/docs`} target="_blank" rel="noreferrer">API · documentación</a>}
            </div>
        </footer>
    );
}
