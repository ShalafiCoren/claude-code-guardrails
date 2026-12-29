# -*- coding: utf-8 -*-
r"""sin_marca_commit.py - hook PreToolUse: los commits no llevan la firma de coautoria de la herramienta.

Para repositorios donde la persona no quiere la linea `Co-Authored-By: Claude ...` en los
mensajes. Claude Code se puede configurar para no ponerla; esto es el freno por si llega
igual: una instruccion depende de que el agente se acuerde, y un hook no.

**`deny`, no `ask`.** Con `bypassPermissions` puesto, un `ask` no frena nada: el harness
concede el permiso solo y el dialogo no llega a salir.

**El falso positivo que hay que evitar**: `git log --grep="Co-Authored-By"` **menciona**
la marca y no la escribe. Contar los commits que la llevan es trabajo legitimo y no se
puede bloquear. Por eso la condicion son DOS cosas: que la orden escriba un commit y que
la marca vaya en el mensaje (en la orden, o en el fichero de `-F`).

    python -I sin_marca_commit.py --prueba     los controles

Registro en <estado>/marca-commit.log (ver rutas.py).
"""
from __future__ import annotations

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rutas  # noqa: E402
from shells import SHELLS  # noqa: E402

REGISTRO = rutas.estado("marca-commit.log")

# La marca. Cualquier coautoria de la herramienta, no solo la de hoy: el nombre del
# modelo cambia cada pocos meses y una lista literal envejece sola.
MARCA = re.compile(r"co-authored-by:\s*(claude|anthropic)", re.I)

# Que la orden ESCRIBA un commit. `git log`, `git show` y `git grep` no escriben.
ESCRIBE = re.compile(r"\bgit\b[^|;&\n]*\bcommit\b(?!\s+--?(?:amend\s+)?(?:no-edit)?\s*$)"
                     r"|\bgit\b[^|;&\n]*\brevert\b|\bgit\b[^|;&\n]*\bcherry-pick\b", re.I)

# Y estas leen, no escriben. Si la orden es de estas, la marca es un patron de
# busqueda y punto.
SOLO_LEE = re.compile(r"\bgit\s+(log|show|grep|diff|blame|rev-list|shortlog)\b", re.I)


def hay_marca(orden):
    """(bloquea, motivo). Solo bloquea si ESCRIBE un commit y la marca va dentro."""
    if not orden or not orden.strip():
        return False, ""
    if not ESCRIBE.search(orden):
        return False, ""
    # `git log --grep=...` dentro de la misma linea que un commit es raro, pero si la
    # orden entera es de lectura, no se toca.
    if SOLO_LEE.search(orden) and not re.search(r"\bgit\s+commit\b", orden, re.I):
        return False, ""
    if MARCA.search(orden):
        return True, "el mensaje del commit lleva la firma de coautoria"
    # -F fichero / --file=fichero: la marca puede estar en el fichero, no en la orden.
    # LAS COMILLAS VAN FUERA DE LA CAPTURA: con `-F "ruta"`, una clase negada que
    # empiece en la comilla no casaria nunca, y el commit con la marca dentro del
    # fichero pasaria. Lo comprueba el control positivo de ese camino.
    for m in re.finditer(r"(?:-F|--file)[=\s]+[\"']?([^\s\"']+)", orden):
        ruta = m.group(1).strip("\"'")
        try:
            with open(ruta, encoding="utf-8", errors="replace") as f:
                if MARCA.search(f.read()):
                    return True, "el fichero del mensaje (%s) lleva la firma" % ruta
        except OSError:
            continue
    return False, ""


def apunta(linea):
    try:
        os.makedirs(os.path.dirname(REGISTRO), exist_ok=True)
        with open(REGISTRO, "a", encoding="utf-8") as f:
            f.write(linea + "\n")
    except OSError:
        pass


def prueba():
    """Los dos lados, y el camino del fichero ademas del de la linea.

    Una prueba que solo recorre el camino facil da verde con el fallo dentro. Aqui los
    caminos son dos: la marca escrita en la orden y la marca dentro del `-F`.
    """
    import tempfile                                               # noqa: PLC0415
    casos = [
        (True, 'git commit -m "arreglo\n\nCo-Authored-By: Claude Opus 5 <noreply@anthropic.com>"'),
        (True, "git commit -m 'x' -m 'Co-authored-by: Claude <noreply@anthropic.com>'"),
        (True, 'git commit -am "y\n\nCo-Authored-By: Anthropic <noreply@anthropic.com>"'),
        (False, 'git commit -m "arreglo del separador de rutas"'),
        (False, 'git log --grep="Co-Authored-By" --oneline'),
        (False, 'git log --oneline | grep "Co-Authored-By" | wc -l'),
        (False, 'git show HEAD | grep Co-Authored-By'),
        (False, "python mide_marca.py --prueba"),
        (False, ""),
        (False, 'echo "Co-Authored-By: Claude" > /tmp/nota.txt'),
        (True, 'git commit -m "x\n\nCo-Authored-By: Claude Opus 5 (1M context) '
               '<noreply@anthropic.com>"'),
        # el mensaje largo en PowerShell va en un here-string
        (True, "git commit -m @'\narreglo\n\nCo-Authored-By: Claude <noreply@anthropic.com>\n'@"),
        (False, "git commit -m @'\narreglo del separador\n'@"),
    ]
    ok = 0
    for espera, orden in casos:
        sale, _motivo = hay_marca(orden)
        bien = sale == espera
        ok += bien
        print("  %-8s %-58s %s" % ("BLOQUEA" if espera else "pasa",
                                   orden.replace("\n", "\\n")[:58],
                                   "OK" if bien else "FALLA"))
    # el camino del fichero, que es el que no recorre ninguno de arriba
    total = len(casos)
    fd, tmp = tempfile.mkstemp(prefix="marca_prueba_", suffix=".txt")
    os.close(fd)
    for espera, dentro in ((True, "arreglo\n\nCo-Authored-By: Claude <noreply@anthropic.com>\n"),
                           (False, "arreglo del separador\n")):
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(dentro)
        sale, _m = hay_marca('git commit -F "%s"' % tmp)
        bien = sale == espera
        ok += bien
        total += 1
        print("  %-8s %-58s %s" % ("BLOQUEA" if espera else "pasa",
                                   "git commit -F fichero (marca dentro: %s)" % espera,
                                   "OK" if bien else "FALLA"))
    try:
        os.remove(tmp)
    except OSError:
        pass
    print("\n  %d de %d" % (ok, total))
    return 0 if ok == total else 1


def main():
    if "--prueba" in sys.argv:
        return prueba()
    try:
        # UTF-8 SIEMPRE, no la codificacion de la consola. Ver lee_entero.lee_evento:
        # un mensaje de commit con tildes llega roto y el patron deja de casar. Lo
        # vigila prueba_entrada_utf8.py.
        crudo = sys.stdin.buffer.read()
        ev = json.loads(crudo.decode("utf-8", "replace") or "{}")
    except Exception:                                             # noqa: BLE001
        return 0
    if ev.get("tool_name") not in SHELLS:
        return 0
    orden = (ev.get("tool_input") or {}).get("command") or ""
    bloquea, motivo = hay_marca(orden)
    if not bloquea:
        return 0
    apunta("%s  DENIEGA · %s" % (
        __import__("time").strftime("%Y-%m-%d %H:%M:%S"), motivo))
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason":
                "Este repositorio no lleva la firma de coautoria en los commits. Quita "
                "la linea `Co-Authored-By: ...` del mensaje y repite. (%s)" % motivo,
        }
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore
    except Exception:                                              # noqa: BLE001
        pass
    if "--prueba" in sys.argv:
        sys.exit(main())
    try:
        sys.exit(main())
    except Exception:                                             # noqa: BLE001
        # un vigilante no frena lo que vigila. Y por eso `--prueba` corre el codigo
        # SIN este except: si no, un fallo propio saldria como «no hay marca».
        sys.exit(0)
