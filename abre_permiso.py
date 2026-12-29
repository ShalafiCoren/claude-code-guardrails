# -*- coding: utf-8 -*-
"""abre_permiso.py - abre (o cierra) el permiso de protege_memoria.py.

La persona lo lanza a mano, desde el terminal de Claude Code con `!` delante o desde
cualquier otra consola:

    python abre_permiso.py            abre el permiso; vale PROTEGE_MINUTOS (15)
    python abre_permiso.py --cierra   lo quita antes de que caduque

Usa las mismas variables de entorno que el hook (PROTEGE_PERMISO, PROTEGE_MINUTOS,
GUARDRAILS_ESTADO). Si el hook corre con otras, este script abre otro fichero.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import protege_memoria as P  # noqa: E402


def main():
    if "--cierra" in sys.argv:
        try:
            os.remove(P.PERMISO)
            print("permiso cerrado: %s" % P.PERMISO)
        except FileNotFoundError:
            print("no habia permiso abierto: %s" % P.PERMISO)
        return 0
    carpeta = os.path.dirname(P.PERMISO)
    if carpeta:
        os.makedirs(carpeta, exist_ok=True)
    with open(P.PERMISO, "w", encoding="utf-8") as f:
        f.write("ok\n")
    hasta = time.localtime(time.time() + P.VIGENCIA)
    print("permiso abierto hasta las %s (%d min): %s"
          % (time.strftime("%H:%M", hasta), P.VIGENCIA // 60, P.PERMISO))
    return 0


if __name__ == "__main__":
    sys.exit(main())
