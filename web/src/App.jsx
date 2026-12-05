import {Routes, Route, useLocation} from 'react-router-dom'
import Encabezado from "./componentes/Encabezado";
import PieDePagina from "./componentes/PieDePagina";
import Home from "./paginas/Home";
import Planificador from "./paginas/Planificador";
import Mapa from "./paginas/Map";
import AboutUs from "./paginas/AboutUs";
import Resources from "./paginas/Resources";
import Calendario from "./paginas/Calendario";
import { useEffect } from 'react';

function App() {
  const {pathname} = useLocation();
  useEffect(()=> {window.scrollTo(0, 0)}, [pathname]);

  return (
    <>
      <Encabezado/>
      <Routes>
        <Route path="/" element={<Home/>}/>
        <Route path="/planificador" element={<Planificador/>}/>
        <Route path="/calendario" element={<Calendario/>}/>
        <Route path="/mapa" element={<Mapa/>}/>
        <Route path="/about" element={<AboutUs/>}/>
        <Route path="/resources" element={<Resources/>}/>
      </Routes>
      <PieDePagina/>
    </>
  )
}

export default App
