# -*- coding: utf-8 -*-
"""rutas.py - dónde guardan su estado los ganchos, y dónde está el proyecto.

Una sola regla para todos, para que no se separen:

    GUARDRAILS_ESTADO       la carpeta de estado, si está puesta
    ~/.claude/guardrails    si no

Cada gancho escribe ahí su propio fichero o su subcarpeta. Las pruebas ponen
GUARDRAILS_ESTADO en una carpeta temporal, así no tocan el estado de verdad.
"""
import os


def carpeta():
    """La carpeta de estado. No la crea: la crea quien escribe."""
    return (os.environ.get("GUARDRAILS_ESTADO")
            or os.path.join(os.path.expanduser("~"), ".claude", "guardrails"))


def estado(*partes):
    """Una ruta dentro de la carpeta de estado."""
    return os.path.join(carpeta(), *partes)


def lista(variable):
    """Las rutas de una variable de entorno, separadas por os.pathsep (';' en Windows, ':' en el resto)."""
    return [os.path.expanduser(r.strip())
            for r in (os.environ.get(variable) or "").split(os.pathsep) if r.strip()]


def proyecto(evento=None):
    """La carpeta del proyecto: CLAUDE_PROJECT_DIR, que Claude Code pone a cada gancho, o el cwd del evento."""
    return os.environ.get("CLAUDE_PROJECT_DIR") or (evento or {}).get("cwd") or ""
