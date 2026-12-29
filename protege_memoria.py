# -*- coding: utf-8 -*-
"""protege_memoria.py - hook PreToolUse: los ficheros protegidos no los cambia el agente solo.

El problema de fondo: un fichero de instrucciones o de memoria que dice "no borres
esto" se protege a si mismo. Si el agente escribe la regla, el agente puede
reescribirla; el bucle solo se rompe si el freno esta FUERA del agente, en el harness.
Por eso esto es un hook y no un parrafo mas en las instrucciones.

POR QUE "deny" Y NO "ask". En modo bypassPermissions el harness concede el permiso
solo y el dialogo de "ask" no llega a salir: el fichero se escribe igual. Solo `deny`
frena. Asi que va al reves: DENEGADO por defecto, y el permiso lo abre una persona.

  1) WRITE sobre un fichero protegido que YA EXISTE -> DENEGADO SIEMPRE.
     Write pisa el fichero entero sin obligar a leerlo. Con Edit hay que haberlo
     leido antes (lo exige el propio harness) y el cambio se ve acotado. Este freno
     no lo abre ni el permiso.

  2) Cualquier otro Edit/Write sobre lo protegido -> DENEGADO, salvo que exista un
     permiso vigente. El permiso es un fichero que escribe la persona
     (abre_permiso.py) y vale unos minutos. El motivo de la denegacion dice como se
     abre.

  3) Bash y PowerShell: se deniega la orden cuyo DESTINO de escritura es un fichero
     protegido (redireccion, open(..., "w"), cp/mv/rm, Set-Content,
     [IO.File]::Write...), y tambien la orden que lanza un .py o un .ps1 cuyo texto
     escribe en uno. Leer (grep, cat, ls, wc) no cuenta: frenar eso seria ruido que
     se aprende a ignorar. Mismo permiso que en 2.

Configuracion, por variables de entorno:

  PROTEGE_RUTAS     ficheros y carpetas protegidos, separados por os.pathsep (';' en
                    Windows, ':' en el resto). Una ruta que es carpeta, o que no
                    tiene extension, protege todo lo que cuelga de ella.
                    Por defecto: CLAUDE.md y CLAUDE.local.md del proyecto
                    (CLAUDE_PROJECT_DIR, o el cwd del evento).
  PROTEGE_PERMISO   el fichero de permiso. Por defecto <estado>/permiso-memoria.txt
  PROTEGE_MINUTOS   cuanto vale el permiso desde que se escribe. Por defecto 15.
  PROTEGE_LOG       registro de lo permitido y lo denegado. Por defecto
                    <estado>/memoria-cambios.log
  (<estado> es GUARDRAILS_ESTADO, o ~/.claude/guardrails: ver rutas.py.)

LIMITES:
  - El agente puede escribir el fichero de permiso con una orden de shell. El freno
    no lo impide: lo que da es un paso explicito y un rastro en PROTEGE_LOG.
  - Un fichero protegido casa tambien por su nombre solo: `echo x > otro/CLAUDE.md`
    se deniega aunque sea otro fichero. Falla hacia el lado seguro.
  - Una ruta partida en trozos (variables, concatenaciones) no se ve.
  - Otros programas que escriban por su cuenta no pasan por aqui.

    python -I prueba_protege_memoria.py
"""

import io
import json
import os
import re
import sys
import time

# La salida de un hook la lee Claude Code como UTF-8. En Windows, print()
# usa cp1252 por defecto y falla con un guion largo o unas comillas
# angulares: el hook termina con error y su decision se pierde en silencio.
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import rutas  # noqa: E402
from shells import SHELLS, habla_powershell  # noqa: E402

ESCRIBEN = ("Write", "Edit", "MultiEdit", "NotebookEdit")
POR_DEFECTO = ("CLAUDE.md", "CLAUDE.local.md")


def protegidos(evento=None):
    """(ficheros, carpetas) protegidos, como rutas absolutas."""
    lista = rutas.lista("PROTEGE_RUTAS")
    if not lista:
        base = rutas.proyecto(evento)
        lista = [os.path.join(base, n) for n in POR_DEFECTO] if base else []
    fich, dirs = [], []
    for r in lista:
        r = os.path.abspath(r)
        if os.path.isdir(r) or not os.path.splitext(r)[1]:
            dirs.append(r.rstrip("\\/"))
        else:
            fich.append(r)
    return fich, dirs


PROTEGIDO_FICH, PROTEGIDO_DIR = [], []


def configura(evento=None):
    """Fija las listas protegidas. Se llama al importar y otra vez con el evento."""
    global PROTEGIDO_FICH, PROTEGIDO_DIR
    PROTEGIDO_FICH, PROTEGIDO_DIR = protegidos(evento)


configura()

# LO QUE IMPORTA ES EL DESTINO. Pedir «nombra un protegido Y hay algun indicio de
# escritura en la orden» frena demasiado: `2>/dev/null` lleva un `>`, asi que
# `wc -l notas.md 2>/dev/null` caeria. Un freno que salta en el trabajo normal se
# aprende a ignorar, y entonces no existe. Se exige que el fichero protegido sea el
# DESTINO de la escritura.
REDIR = re.compile(r">>?\s*[\"']?([^\s\"'|;&)]+)")
ABRE = re.compile(
    r"(?:io\.)?open\s*\(\s*[rbu]*[\"']([^\"']+)[\"']\s*,\s*[\"'][wa]"
    r"|shutil\.(?:copy|copy2|move)\s*\([^)]*?,\s*[rbu]*[\"']([^\"']+)[\"']"
    r"|Path\s*\(\s*[rbu]*[\"']([^\"']+)[\"']\s*\)\s*\.write_",
    re.I)
# Los indicios que no llevan el destino pegado a la sintaxis: se pide que el fichero
# protegido este CERCA, no en cualquier punto de la orden. Y en POSICION DE ORDEN: al
# principio, o detras de `;`, `&&`, `||`, `|` o un salto de linea. Sin eso, la
# palabra castellana «del» («la cola del diario») casaria como el `del` de Windows.
SUELTOS = re.compile(
    r"""(?:^|[\n;|&"'])\s*(?:tee|cp|mv|copy|move|rm"""
    r"|Remove-Item|Set-Content|Add-Content|Out-File|Move-Item|Copy-Item|New-Item)\b"
    r"|\bsed\b[^\n]{0,40}\s-i\b",
    re.I | re.M)
CERCA = 90        # caracteres entre el indicio y el nombre del fichero protegido


def _ventana(txt, ini, fin):
    """El trozo de `txt` alrededor de [ini, fin), sin partir una ruta por la mitad.

    Con una ventana fija, una ruta larga que empieza fuera de ella se corta y deja de
    casar: `Get-ChildItem <ruta larga> | ForEach-Object { Rename-Item $_ x }` pasaria.
    Por la izquierda, el borde se alarga hasta donde empieza la palabra que corta. Por
    la derecha, hasta que acaba la orden: en una copia el destino va al final, y un
    origen largo lo dejaria fuera.
    """
    a = max(0, ini - CERCA)
    b = min(len(txt), fin + CERCA)
    while a > 0 and not txt[a - 1].isspace() and txt[a - 1] not in "\"'":
        a -= 1
    while b < len(txt) and txt[b] not in "\n;|&":
        b += 1
    return txt[a:b]

# POWERSHELL escribe con otros verbos y tiene dos formas que el patron de arriba no
# ve: los alias y las llamadas directas a .NET.
#
# Los cmdlet no son palabras corrientes, asi que cuentan en cualquier punto del texto.
# Tambien dentro de un bloque, `ForEach-Object { Remove-Item $_ }`, donde el patron de
# arriba no encuentra posicion de orden. Los alias si lo parecen (`del`, `mi`, `ni`,
# `ac`), asi que exigen posicion de orden y no cuentan detras de una comilla.
# Solo se aplican al texto que va a interpretar PowerShell: ver `habla_powershell`.
PS_CMDLET = re.compile(
    r"\b(?:Set-Content|Add-Content|Clear-Content|Out-File|Tee-Object|Remove-Item|Move-Item"
    r"|Copy-Item|Rename-Item|New-Item)\b"
    r"|\[(?:System\.)?IO\.(?:File|Directory)\]::"
    r"(?:Write|Append|Delete|Move|Copy|Replace|Create)\w*"
    r"|\.(?:Delete|MoveTo|CopyTo)\s*\(",
    re.I)
PS_ALIAS = re.compile(
    r"(?:^|[\n;|&{(])\s*"
    r"(?:del|erase|rd|rmdir|rm|ri|mv|mi|move|cp|cpi|copy|ren|rni|ac|sc|clc|ni|tee)\b",
    re.I | re.M)


def escribe_en(txt):
    """El fichero protegido en el que ese texto ESCRIBE, o None.

    Leerlo no cuenta: `grep`, `cat`, `ls` y `wc` sobre lo protegido son trabajo
    legitimo y frenarlos seria ruido que se aprende a ignorar.
    """
    if not txt:
        return None
    for m in REDIR.finditer(txt):            # destino detras de un > o >>
        t = nombra_protegido(m.group(1))
        if t:
            return t
    for m in ABRE.finditer(txt):             # destino dentro de open(...) y parientes
        for g in m.groups():
            t = nombra_protegido(g or "")
            if t:
                return t
    for m in SUELTOS.finditer(txt):          # sin destino pegado: tiene que estar cerca
        t = nombra_protegido(_ventana(txt, m.start(), m.end()))
        if t:
            return t
    return None


def escribe_en_ps(txt):
    """Lo mismo que `escribe_en`, con el vocabulario de PowerShell encima."""
    t = escribe_en(txt)
    if t or not txt:
        return t
    for patron in (PS_CMDLET, PS_ALIAS):
        for m in patron.finditer(txt):
            t = nombra_protegido(_ventana(txt, m.start(), m.end()))
            if t:
                return t
    return None


# Scripts que se lanzan: si la orden corre un .py o un .ps1, lo que ese script escriba
# tambien cuenta. Es la forma de colar un cambio: `python parchea.py`, con la ruta
# protegida dentro del fichero.
CORRE_SCRIPT = re.compile(r"(?:^|[\s\"'])([A-Za-z]:[^\s\"']+\.(?:py|ps1)|[^\s\"']+\.(?:py|ps1))")


def real(p):
    """La ruta resuelta y normalizada. Resuelve enlaces y junctions: escriba por la
    ruta que escriba, es el mismo fichero y el freno tiene que saltar igual."""
    try:
        return os.path.normcase(os.path.realpath(p))
    except Exception:
        return os.path.normcase(os.path.abspath(p))


def con_rutas_enteras(orden, cwd):
    """Escribe enteras las rutas relativas que, desde `cwd`, caen en una carpeta protegida.

    `nombra_protegido` busca la ruta entera, y una orden escrita desde la carpeta del
    proyecto dice `memory/notas.md`, no la ruta completa. Solo se reescriben las
    carpetas protegidas que cuelgan de `cwd`: con otro cwd, `memory/x.md` es otra
    carpeta y no se toca. Los ficheros protegidos ya casan por su nombre.
    """
    if not orden or not cwd:
        return orden
    base = real(cwd).rstrip("\\/")
    for d in PROTEGIDO_DIR:
        rd = real(d)
        if not rd.startswith(base + os.sep):
            continue
        partes = [re.escape(p) for p in re.split(r"[\\/]+", os.path.relpath(rd, base)) if p]
        if not partes:
            continue
        patron = re.compile(r"(?<![\w:/\\.-])(?:\.[/\\])?" + r"[/\\]".join(partes)
                            + r"(?=[/\\])", re.I)
        orden = patron.sub(lambda m, d=d: d, orden)
    return orden


def protegido(ruta):
    if not ruta:
        return False
    r = real(ruta)
    for f in PROTEGIDO_FICH:
        if r == real(f):
            return True
    for d in PROTEGIDO_DIR:
        rd = real(d)
        if r == rd or r.startswith(rd + os.sep):
            return True
    return False


def nombra_protegido(txt):
    """El nombre del fichero protegido que aparece en el texto, o None.

    Se compara en minusculas y con las dos barras: una orden de Bash escribe
    `C:/proyecto/memory/...` y la lista guarda la ruta con barras de Windows.
    """
    if not txt:
        return None
    t = txt.replace("\\", "/").lower()
    for f in PROTEGIDO_FICH:
        r = f.replace("\\", "/").lower()
        if r in t or os.path.basename(r) in t:
            return os.path.basename(f)
    for dd in PROTEGIDO_DIR:
        r = dd.replace("\\", "/").lower()
        if r in t:
            return dd
    return None


PERMISO = os.environ.get("PROTEGE_PERMISO") or rutas.estado("permiso-memoria.txt")
try:
    VIGENCIA = int(60 * float(os.environ.get("PROTEGE_MINUTOS") or 15))
except ValueError:
    VIGENCIA = 15 * 60
DIARIO = os.environ.get("PROTEGE_LOG") or rutas.estado("memoria-cambios.log")
ABRE_PERMISO = os.path.join(AQUI, "abre_permiso.py")

COMO = (u"Para autorizar, la persona escribe en el terminal  ! python %s  . "
        u"Vale %d minutos." % (ABRE_PERMISO, VIGENCIA // 60))


def permiso_vigente():
    """Un permiso caducado es igual que no tenerlo: si no, el primero que se
    escriba deja la puerta abierta para siempre."""
    try:
        queda = VIGENCIA - (time.time() - os.path.getmtime(PERMISO))
        return queda if queda > 0 else 0
    except Exception:
        return 0


def apunta(linea):
    """Todo cambio permitido o denegado queda escrito, para poder repasar despues
    quien toco lo protegido y cuando."""
    try:
        d = os.path.dirname(DIARIO)
        if d and not os.path.isdir(d):
            os.makedirs(d)
        with io.open(DIARIO, "a", encoding="utf-8") as f:
            f.write(u"%s  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), linea))
    except Exception:
        pass


def responde(decision, motivo):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": decision,
        "permissionDecisionReason": motivo}}, ensure_ascii=False))
    sys.exit(0)


def lee_evento():
    """El evento del harness, decodificado como UTF-8 SIEMPRE. Ver lee_entero.py.

    En Windows `sys.stdin` decodifica con la codificacion de la consola, no con la
    del que escribe: una tilde llega rota, y una ruta con tilde dejaria de casar
    contra la lista protegida, o sea que el freno se abriria solo. Lo vigila
    `prueba_entrada_utf8.py`.
    """
    try:
        crudo = sys.stdin.buffer.read()
    except Exception:
        crudo = (sys.stdin.read() or "").encode("utf-8", "replace")
    return json.loads(crudo.decode("utf-8", "replace") or "{}")


def main():
    try:
        d = lee_evento()
    except Exception:
        return                       # entrada ilegible: no estorbo
    configura(d)
    herramienta = d.get("tool_name", "")
    cwd = d.get("cwd") or ""
    inp = d.get("tool_input") or {}

    # BASH Y POWERSHELL: se mira la orden entera, y ademas los scripts que lance.
    if herramienta in SHELLS:
        cmd = con_rutas_enteras(inp.get("command", "") or "", cwd)
        toca = (escribe_en_ps if habla_powershell(herramienta, cmd) else escribe_en)(cmd)
        if not toca:
            # La orden no escribe, pero puede LANZAR un script que si.
            for g in CORRE_SCRIPT.findall(cmd)[:4]:
                ruta_g = g if (os.path.isabs(g) or not cwd) else os.path.join(cwd, g)
                try:
                    with open(ruta_g, encoding="utf-8", errors="replace") as fh:
                        txt = fh.read(200000)
                except OSError:
                    continue
                txt = con_rutas_enteras(txt, cwd)
                toca = (escribe_en_ps if g.lower().endswith(".ps1") else escribe_en)(txt)
                if toca:
                    break
            if not toca:
                return
        queda = permiso_vigente()
        if queda:
            apunta(u"permitido (%s, quedaban %d min): %s"
                   % (herramienta, int(queda // 60) + 1, toca))
            return
        apunta(u"DENEGADO (%s sin permiso): %s" % (herramienta, toca))
        responde("deny",
                 u"Esa orden escribe en %s, que esta protegido, y no hay permiso "
                 u"vigente. Antes hay que decir a la persona QUE cambia y POR QUE. %s"
                 % (toca, COMO))
        return

    if herramienta not in ESCRIBEN:
        return
    ruta = inp.get("file_path") or inp.get("notebook_path") or ""
    if not protegido(ruta):
        return                       # el resto del disco, sin frenos

    nombre = os.path.basename(ruta)

    # Freno 1: no se pisa entero un fichero sin haberlo leido. Ni con permiso.
    if herramienta == "Write" and os.path.exists(ruta):
        apunta(u"DENEGADO (Write sobre existente): %s" % nombre)
        responde("deny",
                 u"%s ya existe y Write lo sobrescribe entero sin obligar a "
                 u"leerlo. Usa Edit, que exige haberlo leido antes y deja ver "
                 u"que linea cambia. Este freno no lo abre el permiso." % nombre)

    # Freno 2: el resto, solo con permiso vigente.
    queda = permiso_vigente()
    if queda:
        apunta(u"permitido (%s, quedaban %d min): %s"
               % (herramienta, int(queda // 60) + 1, nombre))
        return                       # pasa: la persona lo ha autorizado

    apunta(u"DENEGADO (sin permiso): %s %s" % (herramienta, nombre))
    responde("deny",
             u"%s esta protegido y no hay permiso vigente para %s. Antes hay que "
             u"decir a la persona QUE cambia y POR QUE. %s"
             % (nombre, u"crearlo" if herramienta == "Write" else u"modificarlo", COMO))


if __name__ == "__main__":
    main()
