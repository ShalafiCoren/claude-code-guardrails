# -*- coding: utf-8 -*-
r"""sin_nadie_delante.py - hook PermissionRequest: una peticion de permiso no deja el
trabajo parado esperando a alguien que no esta.

En `bypassPermissions` Claude Code sigue abriendo su ventana de permiso en unos pocos
casos, y ahi se queda la sesion hasta que alguien contesta. Si la persona no esta
delante, el trabajo se para horas.

QUE HACE, en el evento PermissionRequest:
  - lo pide un subagente .............................. contesta que NO y dice como seguir
  - lo pide la sesion y nadie toca el equipo desde hace
    SIN_NADIE_SEGUNDOS (120 por defecto) .............. contesta que NO, igual
  - lo pide la sesion con alguien delante ............. no contesta: sale la ventana de siempre
  - siempre ........................................... una linea en <estado>/permisos-pedidos.jsonl

NUNCA CONTESTA QUE SI. Un permiso solo lo da la persona: esto quita la espera, no la
proteccion. La prueba lo comprueba leyendo este mismo fichero.

`ExitPlanMode` se deja siempre: un plan espera a que alguien lo lea.

Saber si hay alguien delante usa GetLastInputInfo de Windows. En otro sistema no se
puede saber y cuenta como si hubiera alguien: solo se niega lo que piden los subagentes.

PARA QUITARLO: borrar el bloque "PermissionRequest" del settings.json.
PRUEBA: python -I sin_nadie_delante.py --prueba
"""
import ctypes
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rutas  # noqa: E402

REGISTRO = rutas.estado("permisos-pedidos.jsonl")
try:
    QUIETO_S = float(os.environ.get("SIN_NADIE_SEGUNDOS") or 120)
except ValueError:
    QUIETO_S = 120.0
SUYAS = ("ExitPlanMode",)                  # un plan espera a que lo lean: esa ventana se deja siempre


def quieto():
    """Segundos desde la ultima tecla o el ultimo movimiento de raton. Si no se puede saber, 0: como si hubiera alguien."""
    class Ultimo(ctypes.Structure):
        _fields_ = [("largo", ctypes.c_uint), ("cuando", ctypes.c_uint)]
    try:
        u = Ultimo(ctypes.sizeof(Ultimo), 0)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(u)):
            return 0
        return ((ctypes.windll.kernel32.GetTickCount() - u.cuando) & 0xFFFFFFFF) / 1000
    except (AttributeError, OSError):
        return 0


def decide(d, segundos):
    """(contesta, mensaje): contesta es True si se niega sin esperar a nadie."""
    if d.get("tool_name") in SUYAS:
        return False, ""
    if d.get("tool_name") == "AskUserQuestion":
        m = ("No hay nadie delante para contestar esta pregunta. Apunta la duda donde la "
             "persona la vaya a leer y sigue con otra cosa.")
    else:
        m = ("Esto abre una ventana de permiso y no hay nadie delante para contestarla, asi que "
             "la respuesta es NO. No es un fallo del equipo. No lo repitas ni lo hagas por otro "
             "camino. Sigue sin ello y cuentalo en tu respuesta final.")
    return bool(d.get("agent_id")) or segundos >= QUIETO_S, m


def limpia(t):
    from apunta_fallos import limpia as l
    return l(t)


def apunta(d, segundos, niega):
    e = d.get("tool_input") or {}
    que = e.get("command") or e.get("file_path") or json.dumps(e, ensure_ascii=False)
    carpeta = os.path.dirname(REGISTRO)
    if carpeta:
        os.makedirs(carpeta, exist_ok=True)
    with open(REGISTRO, "a", encoding="utf-8") as f:
        f.write(json.dumps({"cuando": time.strftime("%Y-%m-%d %H:%M:%S"), "agente": d.get("agent_id") or "",
                            "herramienta": d.get("tool_name"), "que": limpia(que), "quieto_s": round(segundos),
                            "respuesta": "no" if niega else "ventana"}, ensure_ascii=False) + "\n")


def main():
    d = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
    s = quieto()
    niega, m = decide(d, s)
    try:
        apunta(d, s, niega)
    except Exception:                                        # apuntar no puede impedir contestar
        pass
    if niega:
        sys.stdout.buffer.write(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PermissionRequest",
            "decision": {"behavior": "deny", "message": m}}}).encode())


def prueba():
    q = QUIETO_S
    casos = [("subagente, con alguien delante", {"tool_name": "Bash", "agent_id": "a1"}, 3, True),
             ("subagente, sin nadie", {"tool_name": "Write", "agent_id": "a1"}, q * 10, True),
             ("sesion, sin nadie", {"tool_name": "Bash"}, q + 1, True),
             ("sesion, con alguien delante", {"tool_name": "Bash"}, 5, False),
             ("sesion, justo en el limite", {"tool_name": "Bash"}, q - 1, False),
             ("un plan, sin nadie", {"tool_name": "ExitPlanMode"}, q * 10, False),
             ("una pregunta, sin nadie", {"tool_name": "AskUserQuestion"}, q * 10, True),
             ("vacio", {}, 0, False)]
    mal = 0
    for n, d, s, quiere in casos:
        sale = decide(d, s)[0]
        mal += sale != quiere
        print("%-32s %-8s %s" % (n, "niega" if sale else "ventana", "bien" if sale == quiere else "MAL"))
    texto = open(os.path.abspath(__file__), encoding="utf-8").read()
    si = '"behavior": "' + 'allow"'
    mal += si in texto
    print("nunca contesta que si:", "bien" if si not in texto else "MAL")
    print("%d casos, %d fallos" % (len(casos) + 1, mal))
    return 1 if mal else 0


if __name__ == "__main__":
    sys.exit(prueba() if "--prueba" in sys.argv else main())
