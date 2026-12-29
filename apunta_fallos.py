# -*- coding: utf-8 -*-
r"""apunta_fallos.py - hook PostToolUseFailure: deja rastro de cada herramienta que falla.

POR QUE HACE FALTA. Un hook PostToolUse solo ve lo que sale BIEN. Si una herramienta
falla y el agente la rodea, no queda rastro: el unico registro es lo que el agente
decida contar. Ejemplos de fallos que se pierden asi: un `SyntaxWarning` de Python que
se come dos rutas, un heredoc que falla por un escape, un `taskkill` que no encuentra
el proceso.

QUE HACE. Escribe una linea JSON por fallo en el registro y NO BLOQUEA NADA: sale con 0
siempre. Un vigilante que ademas frena es un vigilante que un dia para el trabajo por
su propio error.

QUE NO GUARDA, a proposito:
  - El contenido de los ficheros. Solo la ruta, el nombre de la herramienta y el
    mensaje de error recortado. Un registro de fallos no es sitio para el texto de un
    documento ni para un prompt.
  - Nada que tenga forma de credencial: si el error lleva dentro algo que parece una
    clave, se sustituye por <recortado>.

Registro: APUNTA_FALLOS_REGISTRO, o <estado>/fallos-herramienta.jsonl (ver rutas.py).

    python -I apunta_fallos.py --resumen
    python -I apunta_fallos.py --prueba    (control positivo, en un registro temporal)
"""
from __future__ import annotations

import io
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rutas  # noqa: E402

REGISTRO = os.environ.get("APUNTA_FALLOS_REGISTRO") or rutas.estado("fallos-herramienta.jsonl")
LARGO_ERROR = 400

# Lo que no se copia al registro aunque venga en el error. El marcador
# `NO-ES-SECRETO` es el mismo que usa `verifica_claves.py`, para que las
# lineas de ejemplo de las pruebas no se recorten.
PELIGROSO = re.compile(
    r"(sk-[A-Za-z0-9_\-]{16,}|ghp_[A-Za-z0-9]{20,}|glpat-[A-Za-z0-9_\-]{16,}"
    r"|Bearer\s+[A-Za-z0-9._\-]{20,}|[A-Za-z0-9+/]{40,}={0,2})")


def limpia(texto):
    if not texto:
        return u""
    t = str(texto)
    if u"NO-ES-SECRETO" in t:
        return t[:LARGO_ERROR]
    return PELIGROSO.sub(u"<recortado>", t)[:LARGO_ERROR]


def de_donde(d):
    """La pista mas util del fallo: que fichero o que orden iba detras."""
    e = d.get("tool_input") or {}
    if not isinstance(e, dict):
        return u""
    for k in ("file_path", "path", "notebook_path", "command", "pattern", "url"):
        if e.get(k):
            return limpia(e[k])[:200]
    return u""


def apunta(d):
    fila = {
        "cuando": time.strftime("%Y-%m-%d %H:%M:%S"),
        "herramienta": d.get("tool_name") or "?",
        "sobre": de_donde(d),
        "error": limpia(d.get("error") or d.get("tool_error")
                        or (d.get("tool_response") if isinstance(d.get("tool_response"), str)
                            else json.dumps(d.get("tool_response"), ensure_ascii=False)
                            if d.get("tool_response") else u"")),
        "sesion": (d.get("session_id") or "")[:12],
    }
    carpeta = os.path.dirname(REGISTRO)
    if carpeta and not os.path.isdir(carpeta):
        os.makedirs(carpeta)
    # 'a' con un solo escritor por linea: cada linea se cierra sola, asi que un
    # corte duro no deja el fichero a medias.
    with io.open(REGISTRO, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(fila, ensure_ascii=False) + u"\n")
    return fila


def resumen(n=25):
    if not os.path.exists(REGISTRO):
        print(u"no hay fallos apuntados todavia (%s)" % REGISTRO)
        return 0
    filas = []
    with io.open(REGISTRO, encoding="utf-8") as fh:
        for l in fh:
            l = l.strip()
            if l:
                try:
                    filas.append(json.loads(l))
                except ValueError:
                    pass
    por_herramienta = {}
    for f in filas:
        por_herramienta[f["herramienta"]] = por_herramienta.get(f["herramienta"], 0) + 1
    print(u"%d fallos apuntados · por herramienta: %s"
          % (len(filas), u", ".join(u"%s %d" % kv for kv in
                                    sorted(por_herramienta.items(),
                                           key=lambda kv: -kv[1]))))
    print()
    for f in filas[-n:]:
        print(u"  %s  %-12s %s" % (f["cuando"], f["herramienta"], f["error"][:96]))
    return 0


def prueba():
    """Control positivo: si esto no escribe una linea, el hook no vale.

    Trabaja sobre un registro temporal, que se borra al acabar: la prueba no deja
    lineas falsas en el registro de verdad.
    """
    global REGISTRO
    import tempfile
    real, carpeta = REGISTRO, tempfile.mkdtemp(prefix="prueba_fallos_")
    REGISTRO = os.path.join(carpeta, "fallos.jsonl")
    try:
        # La marca va en el COMENTARIO, no dentro de la cadena: si entrara en el texto,
        # limpia() la respetaria y dejaria de recortar, que es justo lo que esta prueba
        # comprueba. Y la marca hace falta: sin ella, verifica_claves.py veria la clave
        # falsa como hallazgo real. Se marca la LINEA, no se exceptua el fichero: una
        # excepcion lo dejaria ciego para siempre.
        fila = apunta({"tool_name": "PruebaDelHook", "session_id": "prueba0000",
                       "tool_input": {"file_path": "/no/existe.txt"},
                       "error": "esto es una prueba con una clave falsa dentro: "
                                "sk-1234567890abcdefghijklmnop"})   # NO-ES-SECRETO
        with io.open(REGISTRO, encoding="utf-8") as fh:
            despues = sum(1 for l in fh if l.strip())
        ok_escribe = despues == 1
        ok_recorta = u"<recortado>" in fila["error"] and u"sk-1234" not in fila["error"]
        print(u"  %s  escribe la linea      (0 -> %d)" % (u"OK  " if ok_escribe else u"FALLA", despues))
        print(u"  %s  recorta la credencial %s"
              % (u"OK  " if ok_recorta else u"FALLA", fila["error"][:70]))
        return 0 if (ok_escribe and ok_recorta) else 1
    finally:
        REGISTRO = real
        import shutil
        shutil.rmtree(carpeta, ignore_errors=True)


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    if "--resumen" in sys.argv:
        return resumen()
    if "--prueba" in sys.argv:
        return prueba()
    # modo hook: JSON por la entrada estandar, UTF-8 SIEMPRE. Ver
    # lee_entero.lee_evento: `sys.stdin` decodifica con la codificacion de la consola
    # y un mensaje de error con tildes llegaria roto al registro. Lo vigila
    # prueba_entrada_utf8.py.
    try:
        crudo = sys.stdin.buffer.read().decode("utf-8", "replace")
        d = json.loads(crudo) if crudo.strip() else {}
    except Exception:                                          # noqa: BLE001
        d = {}
    try:
        apunta(d)
    except Exception:                                          # noqa: BLE001
        pass          # un vigilante nunca frena el trabajo que vigila
    return 0


if __name__ == "__main__":
    sys.exit(main())
