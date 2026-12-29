# -*- coding: utf-8 -*-
r"""prueba_cobertura_shell.py - ningun hook mira una sola de las herramientas de ordenes.

EL FALLO. Claude Code puede ofrecer `Bash` y `PowerShell`. Si un hook nombra solo `Bash`,
deja de cubrir `PowerShell` sin dar ningun error, y su banco sigue en verde porque solo
prueba `Bash`. El motivo esta en `shells.py`.

Un aviso en un comentario no sirve. Esto es el `if`:

  1. todo matcher del settings que nombre una herramienta de ordenes las nombra todas;
  2. ningun hook compara `tool_name` con una cadena suelta: usa `SHELLS`.

Lleva control positivo, porque un detector que nunca ha visto el fallo no prueba su
ausencia. Y falla si no encuentra matchers de shell: un cero por no haber podido leer no
es un aprobado.

Lo que NO mira: los hooks de los plugins, y si cada detector entiende la sintaxis de
PowerShell. Eso lo prueba `prueba_protege_memoria.py`.

    python -I prueba_cobertura_shell.py [settings.json]   por defecto, settings.example.json
"""
from __future__ import annotations

import io
import json
import os
import re
import sys

CARPETA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, CARPETA)
from prueba_entrada_utf8 import sin_comentarios  # noqa: E402
from shells import SHELLS  # noqa: E402

SETTINGS = os.path.join(CARPETA, "settings.example.json")
COMPARA = re.compile(r"""(?:==|!=)\s*["'](?:%s)["']""" % "|".join(SHELLS))
NO_SON_HOOK = ("prueba_", "pruebas.py", "shells.py")


def matchers_de_shell(conf):
    """[(evento, matcher)] de los bloques que miran alguna herramienta de ordenes."""
    fuera = []
    for evento, bloques in (conf.get("hooks") or {}).items():
        for b in bloques:
            if set((b.get("matcher") or "").split("|")) & set(SHELLS):
                fuera.append((evento, b["matcher"]))
    return fuera


def matchers_cojos(conf):
    """Los que nombran una herramienta de ordenes y no todas."""
    return [(e, m) for e, m in matchers_de_shell(conf)
            if not set(SHELLS) <= set(m.split("|"))]


def compara_suelta(texto):
    """Lineas que comparan con un nombre suelto. Comentarios y docstrings no cuentan."""
    return [n for n, l in enumerate(sin_comentarios(texto).splitlines(), 1)
            if COMPARA.search(l)]


def prueba(settings):
    fallos = 0
    casos = 0

    def anota(bien, texto):
        nonlocal fallos, casos
        casos += 1
        fallos += 0 if bien else 1
        print(u"[%s] %s" % ("OK " if bien else "MAL", texto))

    conf = json.load(io.open(settings, encoding="utf-8-sig"))
    hay = matchers_de_shell(conf)
    anota(len(hay) >= 1, u"%s tiene %d matchers de shell, y debe haber 1 o mas"
          % (os.path.basename(settings), len(hay)))
    cojos = matchers_cojos(conf)
    anota(not cojos, u"matchers que nombran solo una herramienta: %s" % (cojos or u"ninguno"))

    n = 0
    for nombre in sorted(os.listdir(CARPETA)):
        if not nombre.endswith(".py") or nombre.startswith(NO_SON_HOOK):
            continue
        texto = io.open(os.path.join(CARPETA, nombre), encoding="utf-8", errors="replace").read()
        if "tool_name" not in texto:
            continue
        n += 1
        malas = compara_suelta(texto)
        anota(not malas, u"%-26s %s" % (nombre, u"lineas %s" % malas if malas else u"sin nombre suelto"))
    anota(n >= 1, u"hooks revisados: %d, y debe haber 1 o mas" % n)

    # CONTROL POSITIVO: los dos detectores tienen que ver el fallo escrito a proposito.
    anota(bool(matchers_cojos({"hooks": {"PreToolUse": [{"matcher": "Bash"}]}})),
          u"CONTROL: ve un matcher con solo Bash")
    anota(bool(matchers_cojos({"hooks": {"PreToolUse": [{"matcher": "Write|PowerShell"}]}})),
          u"CONTROL: ve un matcher con solo PowerShell")
    anota(not matchers_cojos({"hooks": {"PreToolUse": [{"matcher": "Write|Bash|PowerShell"}]}}),
          u"CONTROL: acepta un matcher con las dos")
    anota(not matchers_cojos({"hooks": {"PreToolUse": [{"matcher": "Write|Edit"}]}}),
          u"CONTROL: ignora un matcher sin shell")
    anota(bool(compara_suelta(u'if tool == "Bash":\n    pass\n')), u"CONTROL: ve == suelto")
    anota(bool(compara_suelta(u"if tool != 'PowerShell':\n    pass\n")), u"CONTROL: ve != suelto")
    anota(not compara_suelta(u"if tool in SHELLS:\n    pass\n"), u"CONTROL: acepta SHELLS")
    anota(not compara_suelta(u'# antes ponia if tool == "Bash":\nx = 1\n'),
          u"CONTROL: un comentario no cuenta")

    print(u"-" * 70)
    print(u"%d casos · %d fallos" % (casos, fallos))
    return fallos


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore
    except Exception:                                               # noqa: BLE001
        pass
    resto = [a for a in sys.argv[1:] if not a.startswith("--")]
    sys.exit(1 if prueba(resto[0] if resto else SETTINGS) else 0)
