# -*- coding: utf-8 -*-
r"""avisa_config.py - hook ConfigChange: avisa cuando cambia la configuracion de Claude
Code a media sesion.

QUE VIGILA. La configuracion de CLAUDE CODE: settings.json del proyecto y del usuario,
los ajustes locales y los plugins. Lo que apunta es lo que trae el evento; no lee el
fichero.

POR QUE EN EL MOMENTO. Un cambio de configuracion a media sesion cambia como se comporta
el agente (los permisos, los hooks, el entorno), y enterarse dias despues es enterarse
tarde. Un cambio correcto puede dejar ciegas a otras herramientas sin un solo aviso.

NO BLOQUEA, aunque el evento lo permite. Un cambio de configuracion de la persona no es
algo que el agente deba frenar. Lo unico que hace es que quede dicho: una linea en el
registro y un aviso en el contexto del modelo.

NO GUARDA VALORES de credenciales: de una clave con nombre de credencial (password,
token, secret...) solo se apunta la longitud.

Registro: <estado>/config-cambios.jsonl (ver rutas.py).

    python -I avisa_config.py --prueba
    python -I avisa_config.py --historico
"""
from __future__ import annotations

import io
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rutas  # noqa: E402

REGISTRO = rutas.estado("config-cambios.jsonl")

# Lo que NO se copia nunca al registro, ni siquiera recortado. Una foto de la
# configuracion no es sitio para una credencial: se guarda la longitud, no el valor.
CLAVES_PROHIBIDAS = ("password", "token", "secret", "apikey", "api_key",
                     "credential", "authorization", "basicauth")


def limpia(valor, clave=u""):
    if any(p in clave.lower() for p in CLAVES_PROHIBIDAS):
        return u"<no se guarda; %d caracteres>" % len(str(valor or ""))
    t = str(valor)
    return t[:300]


def apunta(d):
    fila = {
        "cuando": time.strftime("%Y-%m-%d %H:%M:%S"),
        "fichero": limpia(d.get("file_path") or d.get("path") or d.get("config_path") or "?"),
        "que": limpia(d.get("change_type") or d.get("reason") or "cambio"),
        "sesion": (d.get("session_id") or "")[:12],
    }
    # si el evento trae las claves que cambiaron, se guardan por su NOMBRE
    cambios = d.get("changed_keys") or d.get("changes")
    if cambios:
        if isinstance(cambios, dict):
            fila["claves"] = sorted(cambios.keys())[:30]
        elif isinstance(cambios, list):
            # `limpia(c, str(c))`, con la cadena tambien como CLAVE, y no `limpia(c)`:
            # sin el segundo argumento, CLAVES_PROHIBIDAS no se consultaria nunca, y
            # una lista como «password=xxx» escribiria el valor entero en el registro.
            fila["claves"] = [limpia(c, str(c)) for c in cambios[:30]]
    carpeta = os.path.dirname(REGISTRO)
    if carpeta:
        os.makedirs(carpeta, exist_ok=True)
    with io.open(REGISTRO, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(fila, ensure_ascii=False) + u"\n")
    return fila


def aviso(fila):
    t = u"La configuracion ha cambiado a media sesion: %s" % fila["fichero"]
    if fila.get("claves"):
        t += u" · claves: " + u", ".join(fila["claves"][:8])
    t += (u"\n  Si algo empieza a comportarse distinto a partir de aqui, mirar esto "
          u"antes que nada. Queda apuntado en %s" % REGISTRO)
    return t


def historico(n=30):
    if not os.path.exists(REGISTRO):
        print(u"sin cambios apuntados (%s)" % REGISTRO)
        return 0
    with io.open(REGISTRO, encoding="utf-8") as fh:
        filas = [json.loads(l) for l in fh if l.strip()]
    print(u"%d cambios apuntados" % len(filas))
    for f in filas[-n:]:
        print(u"  %s  %-40s %s" % (f["cuando"], f["fichero"][-40:],
                                   u", ".join(f.get("claves", []))[:60]))
    return 0


def prueba():
    """Los dos caminos del evento (diccionario y lista), en un registro temporal."""
    global REGISTRO
    import shutil
    import tempfile
    real, carpeta = REGISTRO, tempfile.mkdtemp(prefix="prueba_config_")
    REGISTRO = os.path.join(carpeta, "config-cambios.jsonl")
    try:
        fila = apunta({"file_path": "/proyecto/.claude/settings.json",
                       "session_id": "prueba0000",
                       "changed_keys": {"emojiCompletionEnabled": False,
                                        "basicAuthPassword": "esto-no-debe-guardarse"}})
        with io.open(REGISTRO, encoding="utf-8") as fh:
            despues = sum(1 for l in fh if l.strip())
        escribe = despues == 1

        # EL SEGUNDO CAMINO, EL DE LA LISTA. Es por donde se colaria el valor entero de
        # una credencial si el guard de CLAVES_PROHIBIDAS no se llamara. Un control que
        # solo pasa por el camino facil da verde con el fallo dentro.
        fila2 = apunta({"file_path": "/proyecto/prueba/lista.json",
                        "session_id": "prueba0000",
                        "changes": ["emojiCompletionEnabled=false",
                                    "basicAuthPassword=clave-en-una-lista"]})

        with io.open(REGISTRO, encoding="utf-8") as fh:
            crudo = fh.read()
        sin_dict = u"esto-no-debe-guardarse" not in crudo
        sin_lista = u"clave-en-una-lista" not in crudo
        print(u"  %s  escribe la linea               (0 -> %d)"
              % (u"OK  " if escribe else u"FALLA", despues))
        print(u"  %s  no guarda la clave (dict)      claves: %s"
              % (u"OK  " if sin_dict else u"FALLA", fila.get("claves")))
        print(u"  %s  no guarda la clave (LISTA)     claves: %s"
              % (u"OK  " if sin_lista else u"FALLA", fila2.get("claves")))
        print(u"\n  el aviso que veria el modelo:\n  " + aviso(fila).replace(u"\n", u"\n  "))
        return 0 if (escribe and sin_dict and sin_lista) else 1
    finally:
        REGISTRO = real
        shutil.rmtree(carpeta, ignore_errors=True)


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    if "--prueba" in sys.argv:
        return prueba()
    if "--historico" in sys.argv:
        return historico()
    try:
        # UTF-8 SIEMPRE, no la codificacion de la consola. Ver lee_entero.lee_evento;
        # lo vigila prueba_entrada_utf8.py.
        crudo = sys.stdin.buffer.read().decode("utf-8", "replace")
        d = json.loads(crudo) if crudo.strip() else {}
    except Exception:                                          # noqa: BLE001
        d = {}
    try:
        fila = apunta(d)
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "ConfigChange",
            "additionalContext": aviso(fila)}}, ensure_ascii=False))
    except Exception:                                          # noqa: BLE001
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
