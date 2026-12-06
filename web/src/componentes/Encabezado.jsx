import { NavLink } from "react-router-dom";

export default function Encabezado() {
  return (
    <header className="encabezado">
            <img className="logo" src="/logo.svg" alt="EmberCast" />
            <nav>
                <NavLink to="/">Home</NavLink>
                <NavLink to="/about">About Us</NavLink>
                <NavLink to="/calendario">Calendario</NavLink>
                <NavLink to="/mapa">Mapa</NavLink>
                <NavLink to="/planificador">Planificador</NavLink>
                <NavLink to="/resources">Resources</NavLink>
            
            </nav>
            <a className="boton-chico" href="https://github.com/pauxan707/embercast-mvp" target="_blank" rel="noreferrer">
            Be Part of us </a>
    </header>
  );
}