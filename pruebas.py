# -*- coding: utf-8 -*-
"""pruebas.py - pasa todos los bancos de esta carpeta, uno detras de otro.

    python -I pruebas.py          una vez
    python -I pruebas.py --dos    dos veces seguidas: una prueba que arrastra estado
                                  da verde la primera vez y falla la segunda

Cada banco corre con `python -I`, sin ventana, y con GUARDRAILS_ESTADO en una carpeta
temporal propia, asi que no toca el estado de verdad de los hooks. Sale con 0 si todo
pasa y con 1 si falla algo.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
BANCOS = [
    ["vecindad.py", "--prueba"],
    ["prueba_lee_entero.py"],
    ["prueba_subagentes.py"],
    ["apunta_escritura.py", "--prueba"],
    ["prueba_protege_memoria.py"],
    ["avisa_sombra_python.py", "--prueba"],
    ["prueba_entrada_utf8.py"],
    ["prueba_cobertura_shell.py"],
    ["prueba_repetidos.py"],
    ["verifica_claves.py", "--control"],
    ["sin_marca_commit.py", "--prueba"],
    ["apunta_fallos.py", "--prueba"],
    ["avisa_config.py", "--prueba"],
    ["sin_nadie_delante.py", "--prueba"],
    ["limita_agentes.py", "--prueba"],
]
# Variables que cambian lo que hacen los hooks. Se quitan para que cada banco parta de
# lo suyo y no de la configuracion de quien lo lanza.
AJENAS = ("LEE_ENTERO_RAICES", "PROTEGE_RUTAS", "PROTEGE_PERMISO", "PROTEGE_MINUTOS",
          "PROTEGE_LOG", "REPETIDOS_REGISTRO", "APUNTA_FALLOS_REGISTRO", "LIMITA_CASA",
          "LIMITA_TOPE", "SIN_NADIE_SEGUNDOS")


def ultima(texto):
    lineas = [l.strip() for l in texto.splitlines() if l.strip() and not set(l.strip()) <= set("-")]
    return lineas[-1] if lineas else "(sin salida)"


def una_vuelta(n):
    estado = tempfile.mkdtemp(prefix="pruebas_estado_")
    env = dict(os.environ, GUARDRAILS_ESTADO=estado)
    for k in AJENAS:
        env.pop(k, None)
    malos = 0
    try:
        print("--- vuelta %d" % n)
        for banco in BANCOS:
            t = time.time()
            try:
                p = subprocess.run([sys.executable, "-I", os.path.join(AQUI, banco[0])] + banco[1:],
                                   cwd=AQUI, env=env, capture_output=True, timeout=600,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                rc, salida = p.returncode, (p.stdout + p.stderr).decode("utf-8", "replace")
            except subprocess.TimeoutExpired:
                rc, salida = 124, "se agoto el plazo de 600 s"
            bien = rc == 0
            malos += not bien
            print("  %-5s %-28s %5.1f s  %s" % ("OK" if bien else "FALLA", " ".join(banco),
                                               time.time() - t, ultima(salida)[:70]))
            if not bien:
                print("\n".join("        " + l for l in salida.splitlines()[-15:]))
    finally:
        shutil.rmtree(estado, ignore_errors=True)
    return malos


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    vueltas = 2 if "--dos" in sys.argv else 1
    malos = sum(una_vuelta(n) for n in range(1, vueltas + 1))
    print("\n%d bancos x %d vuelta(s): %d fallos" % (len(BANCOS), vueltas, malos))
    return 1 if malos else 0


if __name__ == "__main__":
    sys.exit(main())
