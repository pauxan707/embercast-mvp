export default function LinkRecurso({ titulo, descripcion, url, texto }){
    return (
        <a className="recurso" href={url} target="_blank">
            <div>
                <h2>{titulo}</h2>
                <p>{descripcion}</p>
                <span>{texto}</span>
            </div>
        </a>
    );
}