import { pedir } from "./cliente";

export const getRegiones = ()=> pedir("/regions");
