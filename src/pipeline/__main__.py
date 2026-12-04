"""para correr el pipeline desde la raíz del repo:
    python -m src.pipeline descargar uy
    python -m src.pipeline normalizar uy
    python -m src.pipeline grilla uy
    python -m src.pipeline calibrar uy v1   (esta se corre a mano)
    python -m src.pipeline armonizar uy
    python -m src.pipeline publicar uy
    python -m src.pipeline diario uy        (todo lo anterior menos calibrar, es lo que corre el servidor)
"""
import argparse
import json

from . import config


def main():
    p = argparse.ArgumentParser(prog="python -m src.pipeline")
    p.add_argument("comando", choices=["descargar", "normalizar", "grilla", "calibrar", "armonizar", "publicar", "diario"])
    p.add_argument("region", nargs="?", default="uy")
    p.add_argument("version", nargs="?", help="solo para calibrar, ej v1")
    p.add_argument("--forzar", action="store_true", help="volver a descargar todo, o sobrescribir una calibración")
    args = p.parse_args()
    r = config.region(args.region)

    if args.comando == "descargar":
        from .descarga import descargar
        resultado = descargar(r, forzar=args.forzar)
    elif args.comando == "normalizar":
        from .normalizar import correr
        resultado = correr(r)
    elif args.comando == "grilla":
        from .grilla import correr
        resultado = correr(r)
    elif args.comando == "calibrar":
        from .calibrar import correr
        resultado = correr(r, args.version or r.calibracion_vigente, forzar=args.forzar)
    elif args.comando == "armonizar":
        from .armonizar import correr
        resultado = correr(r)
    elif args.comando == "publicar":
        from .publicar import correr
        resultado = correr(r)
    elif args.comando == "diario":
        # lo que corre todos los días: todo menos calibrar. si están las variables R2_*, primero se baja
        # del bucket lo que ya había y al final se sube lo nuevo (así funciona en GitHub Actions)
        import time

        from . import armonizar, descarga, grilla, normalizar, publicar, remoto
        resultado = {"r2_bajar": remoto.bajar(r)}
        inicio = time.time()  # después de bajar, para no volver a subir lo que acaba de bajar
        resultado.update({"descargar": descarga.descargar(r, forzar=args.forzar), "normalizar": normalizar.correr(r),
                          "grilla": grilla.correr(r), "armonizar": armonizar.correr(r)})
        resultado["publicar"] = publicar.correr(r)
        resultado["r2_subir"] = remoto.subir(r, resultado["publicar"], inicio)
        if not resultado["publicar"]["publicada"]:
            print(json.dumps(resultado, indent=1, ensure_ascii=False, default=str))
            raise SystemExit("no se publicó: fallaron los controles")  # así la corrida queda en rojo en GitHub
    print(json.dumps(resultado, indent=1, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
