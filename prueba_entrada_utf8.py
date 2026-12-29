# -*- coding: utf-8 -*-
r"""prueba_entrada_utf8.py - ningun hook lee su entrada con la codificacion de la consola.

EL FALLO. `json.loads(sys.stdin.read())` parece correcto y no lo es en Windows:
`sys.stdin` decodifica con la codificacion de la CONSOLA (cp1252), no con la del que
escribe, y el harness escribe UTF-8. Cada tilde llega partida en dos: `día` entra como
`dÃ­a`, un caracter mas. Un `old_string` roto no aparece en el fichero, la vecindad
devuelve «tu old_string no aparece» y el freno pide el fichero ENTERO.

Lo grave es que **no falla: acierta menos**. Con comentarios y mensajes en castellano,
el instrumento se cae justo donde mas se usa. Releer el codigo no lo encuentra; lo
encuentra escribir el `repr` de lo recibido y comparar su longitud con lo enviado.

Un aviso en un comentario no sirve: esto es el `if`. Recorre la carpeta y FALLA si algun
hook vuelve a leer texto de `sys.stdin` para parsearlo.

QUE SE PERMITE Y QUE NO:

  - PROHIBIDO  `json.load(sys.stdin)` y `json.loads(sys.stdin.read())`, y pasar
               `sys.stdin.read()` a cualquier funcion que trate el texto.
  - PERMITIDO  `sys.stdin.buffer.read()` con `.decode("utf-8", ...)`, que es lo unico
               que decodifica igual venga de donde venga.
  - PERMITIDO  `sys.stdin.read()` a secas para VACIAR la entrada sin mirarla (un hook
               al que el harness le manda el evento y no lo usa). Se detecta porque el
               resultado no se asigna ni se pasa a nadie.

Y lleva control positivo: se escribe un hook de mentira con el fallo dentro y tiene que
salir. Un detector que nunca ha visto el fallo no prueba su ausencia.

    python -I prueba_entrada_utf8.py
"""
from __future__ import annotations

import io
import os
import re
import sys
import tempfile

CARPETA = os.path.dirname(os.path.abspath(__file__))

# Lo que no puede aparecer: stdin como TEXTO alimentando a alguien.
MALO = re.compile(
    r"json\.load\s*\(\s*sys\.stdin\s*\)"              # json.load(sys.stdin)
    r"|json\.loads\s*\(\s*sys\.stdin\.read\s*\("      # json.loads(sys.stdin.read()
    r"|=\s*sys\.stdin\.read\s*\(\s*\)"                # x = sys.stdin.read()
    r"|\(\s*sys\.stdin\.read\s*\(\s*\)\s*\)"          # f(sys.stdin.read())
)
# Lo que si vale: bytes y decodificacion explicita.
BUENO = re.compile(r"sys\.stdin\.buffer\.read\s*\(\s*\)")

# Ficheros que no son hooks: los bancos y el lanzador de pruebas.
NO_SON_HOOK = ("prueba_", "pruebas.py")


def sin_comentarios(texto):
    """Quita comentarios y docstrings, para no marcar el fallo CONTADO en la prosa.

    Este mismo fichero explica el fallo escribiendo `json.loads(sys.stdin.read())`
    dentro del docstring. Sin este filtro el control se denunciaria a si mismo.
    """
    fuera = re.sub(r'"""(?:.|\n)*?"""', '""', texto)
    fuera = re.sub(r"'''(?:.|\n)*?'''", "''", fuera)
    fuera = re.sub(r"(?m)^\s*#.*$", "", fuera)
    fuera = re.sub(r"(?m)#[^\n]*$", "", fuera)
    return fuera


def revisa(ruta):
    """(malas, buenas): lineas con el fallo y lineas con la forma correcta."""
    try:
        texto = io.open(ruta, encoding="utf-8", errors="replace").read()
    except OSError:
        return [], []
    limpio = sin_comentarios(texto)
    malas = [n for n, l in enumerate(limpio.splitlines(), 1) if MALO.search(l)]
    buenas = [n for n, l in enumerate(limpio.splitlines(), 1) if BUENO.search(l)]
    return malas, buenas


def hooks(carpeta=None):
    carpeta = carpeta or CARPETA
    fuera = []
    for n in sorted(os.listdir(carpeta)):
        if not n.endswith(".py") or n.startswith(NO_SON_HOOK):
            continue
        ruta = os.path.join(carpeta, n)
        if "sys.stdin" not in io.open(ruta, encoding="utf-8", errors="replace").read():
            continue
        fuera.append(ruta)
    return fuera


def prueba():
    fallos = casos = 0
    revisados = 0
    for ruta in hooks():
        revisados += 1
        casos += 1
        malas, buenas = revisa(ruta)
        nombre = os.path.basename(ruta)
        if malas:
            fallos += 1
            print(u"[MAL] %-26s lee stdin como TEXTO en la(s) linea(s) %s"
                  % (nombre, ", ".join(str(m) for m in malas)))
        else:
            print(u"[OK ] %-26s %s"
                  % (nombre, u"buffer.read() en %s" % ", ".join(str(b) for b in buenas)
                     if buenas else u"vacia stdin sin parsearlo"))

    casos += 1
    if revisados < 1:
        # Un cero puede ser un fallo de recorrido. Si no aparece ningun hook, eso es un
        # hallazgo, no un aprobado.
        print(u"[MAL] no he encontrado ningun hook que lea stdin en %s" % CARPETA)
        fallos += 1

    # CONTROL POSITIVO: un hook de mentira con el fallo dentro TIENE que salir.
    tmp = tempfile.mkdtemp(prefix="entrada_utf8_")
    malo = os.path.join(tmp, "malo.py")
    io.open(malo, "w", encoding="utf-8", newline="\n").write(
        u"import json, sys\n"
        u"def main():\n"
        u"    d = json.loads(sys.stdin.read() or '{}')\n"
        u"    return d\n")
    bueno = os.path.join(tmp, "bueno.py")
    io.open(bueno, "w", encoding="utf-8", newline="\n").write(
        u"import json, sys\n"
        u"def main():\n"
        u"    d = json.loads(sys.stdin.buffer.read().decode('utf-8', 'replace'))\n"
        u"    return d\n")
    # Y el caso que NO debe saltar: el fallo escrito dentro de un comentario.
    contado = os.path.join(tmp, "contado.py")
    io.open(contado, "w", encoding="utf-8", newline="\n").write(
        u"import sys\n"
        u"# antes ponia json.loads(sys.stdin.read()) y estaba mal\n"
        u"d = sys.stdin.buffer.read()\n")

    encuentra = len(hooks(tmp)) == 3
    pilla = bool(revisa(malo)[0])
    calla = not revisa(bueno)[0]
    no_prosa = not revisa(contado)[0]
    for que, bien in ((u"CONTROL: el recorrido encuentra los 3 hooks de mentira", encuentra),
                      (u"CONTROL: pilla el fallo en un hook de mentira", pilla),
                      (u"CONTROL: no marca la forma correcta", calla),
                      (u"CONTROL: el fallo escrito en un comentario no cuenta", no_prosa)):
        casos += 1
        fallos += 0 if bien else 1
        print(u"[%s] %s" % ("OK " if bien else "MAL", que))

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    print(u"-" * 70)
    print(u"%d casos · %d fallos" % (casos, fallos))
    print(u"FIN-PRUEBA-ENTRADA" if not fallos
          else u"ENTRADA MAL: algun hook lee stdin con la codificacion de la consola")
    return fallos


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore
    except Exception:                                               # noqa: BLE001
        pass
    sys.exit(1 if prueba() else 0)
