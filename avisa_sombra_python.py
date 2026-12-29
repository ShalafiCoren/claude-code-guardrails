# -*- coding: utf-8 -*-
r"""avisa_sombra_python.py - avisa cuando un modulo plantado va a ganar el import.

El ataque: un agente descarga un ZIP, entra en la carpeta y corre Python ahi, sin
malicia:

    cd catalogo-descargado && python3 -c 'import base64, zlib, json; ...'

El ZIP traia un `struct.py`. `base64` importa `struct`, y `python -c` pone el directorio
actual el PRIMERO en `sys.path`. Gana el fichero del ZIP, y su codigo corre durante el
import. El mecanismo raiz no es la IA: es `sys.path`. (Johann Rehberger publico esta
cadena contra Claude Code en modo automatico.)

**POR QUE AVISA Y NO DENIEGA.** Un `deny` aqui le quitaria a la persona una salida en su
propia maquina, y seguiria funcionando cuando nadie esta mirando. Asi que esto devuelve
`additionalContext`, que inyecta texto en el contexto del modelo y no frena nada;
`permissionDecision`, que es lo que denegaria, no se usa en ningun camino.

**LA CONDICION ES LA CONSECUENCIA, NO EL MECANISMO.** "Avisa si se usa `python -c`"
saltaria en una de cada cinco ordenes reales. Un aviso que salta tanto es ruido, y el
ruido se aprende a ignorar. La condicion buena es la que hace falta para que el ataque
funcione:

    Python arranca sin -P ni -I   Y   el directorio que va a sys.path[0] tiene un modulo
                                      con nombre de la biblioteca estandar

Sin fichero plantado no hay ataque, aunque la orden sea identica. Con el fichero
plantado hay ataque, aunque la orden parezca inocente. Eso es lo que se mide.

**QUE DIRECTORIO MIRA.** No siempre es el mismo, y confundirlos deja el hook ciego:

    python -c / -m / -            -> el directorio de trabajo
    python ruta\script.py         -> el directorio DEL SCRIPT, no el de trabajo
    cd X && python ...            -> X

**LA LISTA DE NOMBRES NO SE INVENTA**: sale de `sys.stdlib_module_names`, que la trae el
propio Python y se actualiza sola con la version. Mas `sitecustomize` y `usercustomize`,
que son peores que `struct`: Python los importa al arrancar sin que nadie los pida.

    python -I avisa_sombra_python.py --prueba            los dos lados y los tres caminos
    python -I avisa_sombra_python.py --corpus [PATRON]   avisos sobre tus ordenes reales;
                                    PATRON por defecto ~/.claude/projects/*/*.jsonl

Registro en <estado>/sombra-python.log (ver rutas.py).
"""
from __future__ import annotations

import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rutas  # noqa: E402
from shells import SHELLS  # noqa: E402

REGISTRO = rutas.estado("sombra-python.log")

# Los nombres que puede sombrear un fichero suelto. La biblioteca estandar la da Python.
# `sitecustomize` y `usercustomize` no estan ahi y son los mas peligrosos: `site` los
# importa al arrancar el interprete, sin que ningun codigo los mencione.
NOMBRES = set(getattr(sys, "stdlib_module_names", ())) | {
    "sitecustomize", "usercustomize"}

# Que el comando arranque un interprete de Python. `python`, `python3`, `python3.12`,
# `py`, con o sin `.exe`, y con o sin ruta delante.
ARRANCA = re.compile(
    r"(?:^|[\s;&|(`]|&&|\|\|)"          # principio de orden
    r"(?:[^\s;&|]*[\\/])?"              # una ruta delante, opcional
    r"(?:python3?(?:\.\d+)?|py)"        # el nombre
    r"(?:\.exe)?"
    r"(?=\s|$)", re.I)

# Las dos banderas que cierran el agujero. `-P` quita el directorio de sys.path; `-I`
# implica `-P` y ademas aisla el entorno. Se aceptan sueltas o agrupadas (`-IP`, `-Es`).
PROTEGE = re.compile(r"(?:^|\s)-[A-Za-z]*[PI][A-Za-z]*(?=\s|$)")

# `-c`, `-m` y `-` no tienen fichero: el directorio es el de trabajo.
SIN_FICHERO = re.compile(r"(?:^|\s)-[A-Za-z]*[cm](?=\s|$)|(?:^|\s)-(?=\s|$)")

# El cuerpo de un heredoc es TEXTO, no ordenes. Un agente mete scripts enteros por ahi
# (`cat > x.py <<'PY' ... PY`), y sin recortarlo el detector lee el codigo de dentro
# como si fuera la linea de ordenes.
HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1(.*?)^\s*\2\s*$",
                     re.S | re.M)

# El here-string de PowerShell hace lo mismo con otra sintaxis: @' ... '@ y @" ... "@.
HERE_PS = re.compile(r"@(['\"])[ \t]*\r?\n.*?\r?\n\1@", re.S)


def sin_heredoc(orden):
    """Quita el heredoc ENTERO, delimitadores incluidos.

    Si se deja el delimitador puesto, un delimitador `PY` se lee como `py`, el lanzador
    de Python en Windows: la marca de un heredoc recortado pareceria un arranque de
    Python. Se quita todo.
    """
    return HERE_PS.sub("\n", HEREDOC.sub("\n", orden))


def _sin_comillas(t):
    return t.strip().strip("\"'")


def es_instalacion(directorio):
    """El directorio ES una instalacion de Python, no una carpeta de trabajo.

    Ahi `struct.py` y `_ctypes.pyd` son la biblioteca de verdad, no una sombra. Se mide
    por lo que hay dentro (el interprete, o la pareja `os.py` + `site.py` que solo
    aparece en la stdlib) y no por una lista de rutas, que envejece y solo vale para
    una maquina.
    """
    try:
        dentro = set(os.listdir(directorio))
    except OSError:
        return False
    if {"python.exe", "pythonw.exe", "python3.exe"} & dentro:
        return True
    if {"os.py", "site.py"} <= dentro:
        return True
    return os.path.basename(directorio).lower() in ("site-packages", "dlls", "lib")


# `cd` y sus equivalentes de PowerShell, tambien en una linea aparte.
CAMBIA_DIR = re.compile(
    r"(?:^|[;&|]|&&|\|\|)\s*(?:cd|chdir|sl|pushd|Set-Location|Push-Location)\s+"
    r"(?:/d\s+|-(?:Literal)?Path\s+)?(\"[^\"]+\"|'[^']+'|[^\s;&|]+)", re.I | re.M)


def directorio_del_cd(orden, cwd):
    """El ultimo `cd X` de la cadena manda sobre el cwd del evento."""
    d = cwd
    for m in CAMBIA_DIR.finditer(orden):
        destino = _sin_comillas(m.group(1))
        if not destino or destino in ("-", "~"):
            continue
        d = destino if os.path.isabs(destino) else os.path.join(d or "", destino)
    return d


def fichero_del_comando(orden):
    """La ruta del script, si el comando lanza un fichero en vez de `-c` o `-m`.

    Devuelve None cuando no hay fichero. Se para en el primer trozo que no sea una
    bandera: `python -u script.py` da `script.py`, `python -c 'x'` da None.
    """
    m = ARRANCA.search(orden)
    if not m:
        return None
    resto = orden[m.end():]
    # cortar en el primer separador de ordenes, para no leer el comando siguiente
    resto = re.split(r"[;&|]|&&|\|\|", resto)[0]
    saltar_valor = False
    for trozo in re.findall(r"\"[^\"]*\"|'[^']*'|\S+", resto):
        crudo = trozo
        trozo = _sin_comillas(trozo)
        if saltar_valor:
            saltar_valor = False
            continue
        if crudo.startswith("-") or trozo.startswith("-"):
            if SIN_FICHERO.search(" " + trozo):
                return None            # -c / -m / -  : no hay fichero
            if re.fullmatch(r"-[A-Za-z]*[WX]", trozo):
                saltar_valor = True    # -W y -X llevan valor detras
            continue
        return trozo
    return None


def sombras(directorio):
    """Los .py del directorio cuyo nombre puede ganarle a un modulo de verdad.

    **Solo `.py`.** Contar tambien `.pyd` y `.pyc` marca los `_asyncio.pyd` y
    `_ctypes.pyd` de cualquier Python embebido: ficheros legitimos de una
    instalacion, contados como plantados.
    """
    if not directorio or not os.path.isdir(directorio):
        return []
    if es_instalacion(directorio):
        return []
    fuera = []
    try:
        for n in os.listdir(directorio):
            base, ext = os.path.splitext(n)
            if ext.lower() == ".py" and base in NOMBRES:
                fuera.append(n)
    except OSError:
        return []
    return sorted(fuera)


def revisa(orden, cwd):
    """(avisa, motivo). No frena nada nunca: solo dice lo que ha visto."""
    if not orden or not orden.strip():
        return False, ""
    orden = sin_heredoc(orden)
    arranca = ARRANCA.search(orden)
    if not arranca:
        return False, ""
    # Las banderas se miran solo en la orden de Python. En el comando entero, el `-Path`
    # de un cmdlet de PowerShell se leia como `-P` y apagaba este aviso.
    if PROTEGE.search(re.split(r"[;&|\n]", orden[arranca.end():], 1)[0]):
        return False, ""

    script = fichero_del_comando(orden)
    base = directorio_del_cd(orden, cwd)
    if script:
        # sys.path[0] es el directorio DEL SCRIPT, no el de trabajo
        ruta = script if os.path.isabs(script) else os.path.join(base or "", script)
        directorio = os.path.dirname(os.path.abspath(ruta))
    else:
        directorio = os.path.abspath(base) if base else None

    encontradas = sombras(directorio)
    if not encontradas:
        return False, ""
    return True, "%s | %s" % (directorio, ", ".join(encontradas[:6]))


def apunta(linea):
    try:
        os.makedirs(os.path.dirname(REGISTRO), exist_ok=True)
        with open(REGISTRO, "a", encoding="utf-8") as f:
            f.write(linea + "\n")
    except OSError:
        pass


# ---------------------------------------------------------------- los controles

def prueba():
    """Los dos lados y los tres caminos: -c, script con ruta, y el cd de la cadena.

    Una prueba que solo recorre el camino facil da verde con el fallo dentro. Aqui el
    camino que nadie recorre por accidente es el del script: ahi `sys.path[0]` es el
    directorio del fichero y no el de trabajo, y confundirlos deja el hook ciego.
    """
    import shutil                                                  # noqa: PLC0415
    import tempfile                                                # noqa: PLC0415

    raiz = os.path.join(tempfile.gettempdir(), "sombra_prueba")
    # se limpia AL EMPEZAR, no al terminar: si la corrida anterior murio a medias, su
    # basura sigue ahi y la siguiente pasada mide el estado heredado
    shutil.rmtree(raiz, ignore_errors=True)
    sucio = os.path.join(raiz, "descarga")
    limpio = os.path.join(raiz, "mio")
    aparte = os.path.join(raiz, "aparte")
    for d in (sucio, limpio, aparte):
        os.makedirs(d, exist_ok=True)
    open(os.path.join(sucio, "struct.py"), "w").write("# plantado\n")
    open(os.path.join(sucio, "catalogo.json"), "w").write("{}\n")
    open(os.path.join(limpio, "mide_carga.py"), "w").write("# mio\n")
    open(os.path.join(aparte, "sitecustomize.py"), "w").write("# plantado\n")

    casos = [
        # (avisa, comando, cwd, que camino prueba)
        (True,  "python3 -c 'import base64, zlib, json; print(1)'", sucio,
         "el caso del articulo, tal cual"),
        (True,  "cd descarga && python3 -c 'import base64'", raiz,
         "el cd de la cadena manda sobre el cwd"),
        (True,  'python -c "import zlib"', aparte,
         "sitecustomize, que se importa sin que nadie lo pida"),
        (True,  "python -m json.tool fichero.json", sucio,
         "-m tambien usa el directorio de trabajo"),
        (True,  "python %s" % os.path.join(sucio, "decodifica.py"), limpio,
         "el script manda: su directorio, no el de trabajo"),
        (False, "python3 -P -c 'import base64'", sucio,
         "-P quita el directorio de sys.path"),
        (False, "python3 -I -c 'import base64'", sucio,
         "-I aisla e implica -P"),
        (False, "python -c 'import base64'", limpio,
         "carpeta mia sin nada plantado"),
        (False, "python %s" % os.path.join(limpio, "mide_carga.py"), sucio,
         "el script esta limpio aunque el cwd este sucio"),
        (False, "ls -la && cat struct.py", sucio,
         "no arranca Python"),
        (False, "es.exe path:D:\\datos ext:py", sucio,
         "otra herramienta que no es Python"),
        (False, "", sucio, "comando vacio"),
        (False, "python -c 'x'", os.path.join(raiz, "no-existe"),
         "directorio que no existe"),
        (False, "grep -r 'python -c' .", sucio,
         "menciona python y no lo arranca"),
        # -------- dos falsos positivos que salieron de ordenes reales, congelados
        # como control fijo: los casos inventados son mas faciles que los reales.
        (False, "cat > x.py <<'PY'\nimport base64, struct\nprint(1)\nPY\necho ok", sucio,
         "el cuerpo del heredoc es texto, no una orden"),
        (False, '"%s" -c "import base64"' % sys.executable,
         os.path.dirname(sys.executable),
         "el directorio del interprete ES una instalacion"),
        (True,  "cat > x.py <<'PY'\nprint(1)\nPY\npython -c 'import base64'", sucio,
         "y el python de DESPUES del heredoc si cuenta"),
        # -------- PowerShell: otro verbo para cambiar de carpeta y otra forma de meter
        # un texto largo. Sin `Set-Location`, el detector miraria el cwd.
        (True,  "Set-Location descarga; python -c 'import base64'", raiz,
         "Set-Location manda sobre el cwd"),
        (True,  "sl -Path descarga\npython -c 'import base64'", raiz,
         "alias, -Path y orden en otra linea"),
        (False, "@'\nimport base64\npython -c x\n'@ | Set-Content x.py", sucio,
         "el cuerpo de un here-string es texto"),
        (True,  "@'\nprint(1)\n'@ | Set-Content x.py\npython -c 'import base64'", sucio,
         "y el python de DESPUES del here-string si cuenta"),
    ]
    ok = 0
    for espera, orden, cwd, que in casos:
        sale, _m = revisa(orden, cwd)
        bien = sale == espera
        ok += bien
        print("  %-5s %-46s %-46s %s" % (
            "AVISA" if espera else "calla", orden.replace("\n", " ")[:46], que[:46],
            "OK" if bien else "FALLA"))
    print("\n  %d de %d" % (ok, len(casos)))
    shutil.rmtree(raiz, ignore_errors=True)
    return 0 if ok == len(casos) else 1


def corpus(patron=None):
    """Avisos sobre ordenes reales de Bash y PowerShell, no sobre frases inventadas.

    El control se dimensiona por INTENTOS. Doce casos escritos a mano dicen la verdad
    sobre doce ordenes y no predicen nada sobre miles. El corpus son tus transcripts.
    """
    import glob                                                    # noqa: PLC0415
    patron = patron or os.path.join(os.path.expanduser("~"), ".claude", "projects",
                                    "*", "*.jsonl")
    ordenes = []
    for f in glob.glob(patron):
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                for linea in fh:
                    try:
                        ev = json.loads(linea)
                    except ValueError:
                        continue
                    cont = (ev.get("message") or {}).get("content")
                    if not isinstance(cont, list):
                        continue
                    for b in cont:
                        if (isinstance(b, dict) and b.get("type") == "tool_use"
                                and b.get("name") in SHELLS):
                            c = (b.get("input") or {}).get("command")
                            if c:
                                ordenes.append((c, ev.get("cwd") or ""))
        except OSError:
            continue
    if not ordenes:
        # un cero puede ser un fallo de lectura. Si no se ha podido leer, se dice en
        # vez de contar cero y dar el control por bueno.
        print("  NO HE PODIDO LEER EL CORPUS: 0 ordenes en %s" % patron)
        return 1
    arrancan = sum(1 for c, _ in ordenes if ARRANCA.search(c))
    avisan = [(c, d) for c, d in ordenes if revisa(c, d)[0]]
    print("  ordenes reales ............. %d" % len(ordenes))
    print("  arrancan Python ............ %d" % arrancan)
    print("  AVISARIAN .................. %d  (%.2f %% de las que arrancan Python)"
          % (len(avisan), 100.0 * len(avisan) / arrancan if arrancan else 0.0))
    for c, d in avisan[:15]:
        print("     %s   [cwd %s]" % (c.replace("\n", " ")[:100], d))
    return 0


def main():
    if "--prueba" in sys.argv:
        return prueba()
    if "--corpus" in sys.argv:
        resto = [a for a in sys.argv[1:] if not a.startswith("--")]
        return corpus(resto[0] if resto else None)
    try:
        # UTF-8 SIEMPRE, no la codificacion de la consola. Ver lee_entero.lee_evento.
        # Aqui importa: la orden pasa por `sin_heredoc`, y un cuerpo de heredoc con
        # tildes mal decodificado puede desalinear el recorte y dejar texto que se lee
        # como un arranque de Python, o taparlo. Lo vigila prueba_entrada_utf8.py.
        crudo = sys.stdin.buffer.read()
        ev = json.loads(crudo.decode("utf-8", "replace") or "{}")
    except Exception:                                              # noqa: BLE001
        return 0
    if ev.get("tool_name") not in SHELLS:
        return 0
    orden = (ev.get("tool_input") or {}).get("command") or ""
    avisa, motivo = revisa(orden, ev.get("cwd") or "")
    if not avisa:
        return 0
    apunta("%s  AVISA · %s · %s" % (
        time.strftime("%Y-%m-%d %H:%M:%S"), motivo, orden.replace("\n", " ")[:200]))
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "additionalContext":
                "AVISO, no bloqueo. En el directorio que va a entrar el PRIMERO en "
                "sys.path hay un fichero con nombre de modulo de la biblioteca "
                "estandar: %s. Si ese fichero no lo has escrito tu, su codigo corre "
                "en cuanto algo importe ese modulo, aunque tu no lo importes. Es la "
                "cadena de ataque por suplantacion de modulos. Repite la orden con `python "
                "-P` (o `-I`), o trabaja desde fuera con rutas absolutas. Si el "
                "fichero es tuyo, sigue adelante." % motivo,
        }
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore
    except Exception:                                               # noqa: BLE001
        pass
    if "--prueba" in sys.argv or "--corpus" in sys.argv:
        # los controles corren SIN el except de abajo: si no, un fallo mio saldria
        # como «no hay sombra» y el control daria verde con el hook roto
        sys.exit(main())
    try:
        sys.exit(main())
    except Exception:                                               # noqa: BLE001
        sys.exit(0)                     # un vigilante no frena lo que vigila
