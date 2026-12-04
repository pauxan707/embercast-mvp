import {Routes, Route} from 'react-router-dom'
import './App.css'
import Encabezado from "./componentes/Encabezado";
import PieDePagina from "./componentes/PieDePagina";
import Home from "./paginas/Home";
import Planificador from "./paginas/Planificador";
import Mapa from "./paginas/Map";
import AboutUs from "./paginas/AboutUs";
import Resources from "./paginas/Resources";

function App() {

  return (
    <>
      <Encabezado/>
      <Routes>
        <Route path="/" element={<Home/>}/>
        <Route path="/planificador" element={<Planificador/>}/>
        <Route path="/mapa" element={<Mapa/>}/>
        <Route path="/about" element={<AboutUs/>}/>
        <Route path="/resources" element={<Resources/>}/>
      </Routes>
      <PieDePagina/>
    </>
  )
}

export default App
