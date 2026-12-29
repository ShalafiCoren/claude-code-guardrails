# -*- coding: utf-8 -*-
r"""shells.py - las herramientas de Claude Code que ejecutan órdenes. Una sola lista.

Claude Code puede ofrecer dos herramientas de órdenes: `Bash` y, según la versión y la
configuración, `PowerShell`. Un freno que nombra solo una deja de cubrir la otra sin dar
ningún error: sus pruebas siguen en verde porque solo prueban la que nombra.

Por eso la lista vive aquí y no en cada gancho. `prueba_cobertura_shell.py` falla si un
matcher del settings o un `if` vuelve a nombrar una sola.
"""
import re

SHELLS = ("Bash", "PowerShell")

# `powershell -Command "..."` lanzado desde Bash se interpreta igual que la herramienta.
LANZA_PS = re.compile(r"(?:^|[\s\"'&;|(])(?:powershell|pwsh)(?:\.exe)?(?=[\s\"']|$)", re.I)


def habla_powershell(herramienta, orden=""):
    """True si el texto de la orden lo va a interpretar PowerShell."""
    return herramienta == "PowerShell" or bool(LANZA_PS.search(orden or ""))
