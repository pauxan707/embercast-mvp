"""para correr el pipeline desde la raíz del repo:
    python -m src.pipeline descargar uy
    python -m src.pipeline normalizar uy
    python -m src.pipeline grilla uy
    python -m src.pipeline calibrar uy v1   (esta se corre a mano)
"""
import argparse
import json

from . import config


def main():
    p = argparse.ArgumentParser(prog="python -m src.pipeline")
    p.add_argument("comando", choices=["descargar", "normalizar", "grilla", "calibrar"])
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
    print(json.dumps(resultado, indent=1, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
