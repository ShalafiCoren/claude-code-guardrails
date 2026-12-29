# -*- coding: utf-8 -*-
r"""vecindad.py - que hay que leer de un fichero grande para editarlo con criterio.

lee_entero.py exige leer entero un fichero antes de editarlo. En un fichero grande eso
cuesta mucho y casi nunca hace falta: basta con la zona que se toca y con quien la
usa. Este modulo calcula esa zona: recibe el fichero y el `old_string` de la edicion,
y devuelve los tramos que hay que haber leido.

POR QUE SE CALCULA Y NO SE ESCRIBE A MANO. Una cabecera escrita a mano al principio
del fichero (contratos, mapa de zonas) puede AYUDAR a entenderlo, pero no puede
AUTORIZAR a no leerlo: lo que la cabecera omite no falla, da permiso. Lo calculado no
depende de que nadie escriba nada.

  .py   el nodo del AST que contiene la edicion (funcion, clase, o sentencia de primer
        nivel que ata nombres) MAS los sitios que usan esos nombres. Los usos son la
        otra parte del programa que se puede pelear con la edicion.
  .ps1  el parser nativo de PowerShell
        ([System.Management.Automation.Language.Parser]::ParseFile), que da funciones
        con sus lineas exactas y sin instalar nada. Hace falta `powershell` o `pwsh`
        en el PATH; si no estan, no hay vecindad.
  .md   la seccion entre encabezados, mas la cabecera del documento.
  .js   la funcion o la clase, por regex y conteo de llaves, mas quien usa el nombre.
  .jsx  Aproximado, no exacto: por eso el bloque tiene que cerrar sus llaves o se
  .ts   descarta.
  .tsx

CUANDO NO HAY VECINDAD, NO SE INVENTA. Un `old_string` que no aparece, un script plano
sin funciones, un fichero que no se puede parsear: se devuelve None y quien llama sigue
exigiendo el fichero entero. Fallar hacia el lado seguro es el unico modo de que
relajar la cobertura no abra un agujero.

    python -I vecindad.py --prueba
"""
from __future__ import annotations

import ast
import io
import os
import re
import shutil
import subprocess
import sys

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# Contexto que se añade a cada lado del tramo: un `def` lleva encima su decorador y su
# comentario, y un llamador se entiende con las lineas de alrededor.
MARGEN = 6


def _lineas_de(texto, aguja):
    """(primera, ultima) linea de cada aparicion de `aguja`. Vacio si no esta.

    Se devuelven las DOS lineas, no solo la primera: un `old_string` de cinco lineas
    puede empezar en un elemento y acabar en el siguiente, y quedarse con el inicio
    daria una zona que no cubre la edicion entera.
    """
    if not aguja:
        return []
    fuera, desde = [], 0
    while True:
        i = texto.find(aguja, desde)
        if i < 0:
            return fuera
        ini = texto.count("\n", 0, i) + 1
        # La ultima linea es la del ULTIMO CARACTER, no una mas. Contar los saltos de
        # la aguja se pasa por uno cuando el old_string acaba en "\n" (lo normal) y
        # señala la linea siguiente, fuera de la funcion.
        fin = texto.count("\n", 0, i + len(aguja) - 1) + 1
        fuera.append((ini, fin))
        desde = i + max(len(aguja), 1)


def _funde(tramos, total):
    """Ordena y funde los tramos que se tocan o se solapan."""
    if not tramos:
        return []
    limpios = []
    for ini, fin, et in sorted((max(1, a), min(b, total), c) for a, b, c in tramos):
        if limpios and ini <= limpios[-1][1] + 1:
            a, b, c = limpios[-1]
            limpios[-1] = (a, max(b, fin), c if c == et else c + " + " + et)
        else:
            limpios.append((ini, fin, et))
    return limpios


# --- Python ------------------------------------------------------------------

# Nodos que son ESTRUCTURA dentro de un dato: un elemento de una lista, una ficha,
# una entrada de diccionario. No entra `Constant` a proposito: descender hasta la
# cadena de texto daria una zona de una linea, que no deja ver la ficha a la que
# pertenece. Se para en el contenedor mas pequeño que sigue siendo legible.
_ELEMENTO = (ast.Call, ast.Dict, ast.List, ast.Tuple, ast.Set)


def _elemento(nodo, ln, minimo=2):
    """(ini, fin) del elemento mas pequeño de `nodo` que contiene la linea `ln`.

    None si `nodo` no es una asignacion, si no tiene elementos, o si descender no
    ahorra nada (el elemento es casi el nodo entero).

    POR QUE. Un fichero de datos puede ser UNA sola constante que ocupa casi todo el
    fichero. La constante como zona daria el 98 % del fichero, la vecindad no serviria
    y el freno pediria el fichero entero para tocar una ficha de cinco lineas. Un
    fichero de datos no tiene funciones donde agarrarse: la unidad es el elemento.
    """
    valor = getattr(nodo, "value", None)
    if valor is None or not isinstance(valor, _ELEMENTO):
        return None
    entero = getattr(nodo, "end_lineno", 0) - nodo.lineno
    mejor = None
    for hijo in ast.walk(valor):
        if hijo is valor or not isinstance(hijo, _ELEMENTO):
            continue
        a = getattr(hijo, "lineno", None)
        b = getattr(hijo, "end_lineno", None)
        if a is None or b is None or not (a <= ln <= b) or b - a < minimo:
            continue
        if mejor is None or (b - a) < (mejor[1] - mejor[0]):
            mejor = (a, b)
    if mejor is None:
        return None
    # Si el elemento es casi la constante entera, descender no aporta y solo añade
    # un tramo mas. Se devuelve None y queda la constante, como antes.
    if (mejor[1] - mejor[0]) >= entero * 0.8:
        return None
    return mejor


# Sentencias de primer nivel que tienen cuerpo. Solo sirve para la etiqueta: lo que
# decide si una sentencia es zona son los nombres que ata, no su tipo.
_BLOQUE = {ast.If: u"if", ast.For: u"for", ast.While: u"while", ast.With: u"with",
           ast.Try: u"try", ast.AsyncFor: u"for", ast.AsyncWith: u"with"}


def _liga_nombres(nodo):
    """Los nombres que una sentencia de primer nivel deja atados en el modulo.

    ES LO QUE DECIDE SI UNA SENTENCIA ES ZONA, y no su tipo. Una sentencia que no ata
    ningun nombre no puede chocar por nombre con nadie, asi que dar su tramo seria
    aflojar el freno sin ganar nada: se devuelve el conjunto vacio y quien llama no la
    mete en el indice.

    LOS IMPORTS NO CUENTAN A PROPOSITO. Un import cambia lo que ve TODO el fichero, o
    sea que su vecindad es el fichero entero por definicion. Contarlo dejaria editar
    `import os` habiendo leido siete lineas.
    """
    fuera = set()
    for h in ast.walk(nodo):
        if isinstance(h, ast.Name) and isinstance(h.ctx, ast.Store):
            fuera.add(h.id)
        elif isinstance(h, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            fuera.add(h.name)
    return fuera


def de_python(texto, objetivo, total):
    """El nodo que contiene cada linea objetivo, mas quien lo llama.

    Se coge el nodo MAS INTERNO que contiene la linea, para no devolver la clase
    entera cuando lo que se toca es un metodo. Y si la edicion cae fuera de toda
    funcion —codigo de modulo, una constante— no hay nodo y se devuelve None: ahi la
    vecindad no significa nada y el fichero se lee entero.
    """
    try:
        arbol = ast.parse(texto)
    except (SyntaxError, ValueError):
        return None
    nodos = [n for n in ast.walk(arbol)
             if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
             and getattr(n, "end_lineno", None)]
    # UNA SENTENCIA DE PRIMER NIVEL TAMBIEN ES UNA ZONA: una constante (`TABLA = [...]`),
    # una asignacion a tupla (`areas, n = [], 0`), un `if` o un `for` de modulo. Una
    # lista al nivel de modulo no cae dentro de ninguna funcion, y sin esto el freno
    # pediria el fichero entero. Su extension es la zona y quien usa el nombre es el
    # llamador, igual que con una funcion.
    #
    # LO QUE DECIDE ES LO QUE ATA, NO EL TIPO DE SENTENCIA. Una sentencia que no deja
    # ningun nombre atado no puede pelearse por nombre con nadie, asi que no entra: sin
    # ese filtro, "todo es zona" y el freno deja de acotar. Y el buscador de usos de mas
    # abajo sigue trayendo a quien toca esos nombres, que es la mitad por la que el
    # freno existe; si eso se come el fichero, el 80 % de `calcula` lo devuelve entero.
    for n in arbol.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue                      # ya entraron por el ast.walk de arriba
        if not getattr(n, "end_lineno", None):
            continue
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            continue                      # un import lo ve el fichero entero
        liga = _liga_nombres(n)
        if not liga:
            continue
        corto = sorted(liga)
        etiqueta = u", ".join(corto[:3]) + (u"..." if len(corto) > 3 else u"")
        clase = _BLOQUE.get(type(n))
        # `name` es solo la etiqueta que se le enseña a quien lee; los nombres que
        # cuentan para buscar usos van en `_liga`, porque aqui pueden ser varios.
        n.name = (u"%s de la linea %d (%s)" % (clase, n.lineno, etiqueta)
                  if clase else etiqueta)
        n._liga = liga
        nodos.append(n)
    tramos, nombres = [], set()
    for ln in objetivo:
        dentro = [n for n in nodos if n.lineno <= ln <= n.end_lineno]
        if not dentro:
            return None
        n = min(dentro, key=lambda x: x.end_lineno - x.lineno)   # el mas interno
        elem = _elemento(n, ln)
        if elem is None:
            tramos.append((n.lineno - MARGEN, n.end_lineno, n.name))
        else:
            a, b = elem
            # La primera linea de la constante va tambien: sin ella se lee la ficha
            # sin saber de que lista cuelga.
            tramos.append((n.lineno, min(n.lineno + 1, n.end_lineno),
                           u"cabeza de " + n.name))
            tramos.append((a - MARGEN, b, u"%s, el elemento de la linea %d" % (n.name, ln)))
        # `_liga` solo lo llevan las sentencias de primer nivel, que pueden atar varios
        # nombres a la vez (`areas, n = [], 0`). Una funcion o una clase atan el suyo.
        nombres.update(getattr(n, "_liga", None) or {n.name})
    if not tramos:
        return None

    # Quien lo usa. Es la mitad que da sentido a esto: el fallo que se quiere evitar es
    # el de dos sitios del mismo programa que pelean sin verse.
    #
    # POR AST, NO POR EXPRESION REGULAR. Buscar el nombre en el TEXTO encuentra una
    # constante de una letra (`T`) decenas de veces dentro de la prosa de las cadenas,
    # y la vecindad crece sin motivo. Un `ast.Name` en modo Load es exacto: cuenta los
    # usos de verdad y no lo que se le parece en una cadena. Ademas vale igual para
    # funcion y para constante.
    usos = {}
    for nodo in ast.walk(arbol):
        if (isinstance(nodo, ast.Name) and isinstance(nodo.ctx, ast.Load)
                and nodo.id in nombres and getattr(nodo, "lineno", None)):
            usos.setdefault(nodo.id, set()).add(nodo.lineno)
    for nom, lineas in usos.items():
        for ln in sorted(lineas):
            if any(a <= ln <= b for a, b, _ in tramos):
                continue
            tramos.append((ln - 2, ln + 2, "usa " + nom))
    return _funde(tramos, total)


# --- PowerShell --------------------------------------------------------------

def de_powershell(ruta, objetivo, total):
    """Funciones y sus lineas, por el parser nativo de PowerShell. Sin dependencias."""
    orden = (
        "$t=[ref]$null; $e=[ref]$null; "
        "$a=[System.Management.Automation.Language.Parser]::ParseFile('%s',$t,$e); "
        "$a.FindAll({param($n) $n -is "
        "[System.Management.Automation.Language.FunctionDefinitionAst]},$true) | "
        "ForEach-Object { '{0}|{1}|{2}' -f $_.Name,"
        "$_.Extent.StartLineNumber,$_.Extent.EndLineNumber }" % ruta.replace("'", "''")
    )
    exe = shutil.which("powershell") or shutil.which("pwsh")
    if not exe:
        return None                      # sin PowerShell no hay parser: se lee entero
    try:
        p = subprocess.run([exe, "-NoProfile", "-Command", orden],
                           capture_output=True, text=True, timeout=25,
                           encoding="utf-8", errors="replace", creationflags=NOWIN)
    except Exception:
        return None
    funcs = []
    for linea in (p.stdout or "").splitlines():
        partes = linea.strip().split("|")
        if len(partes) == 3 and partes[1].isdigit() and partes[2].isdigit():
            funcs.append((partes[0], int(partes[1]), int(partes[2])))
    if not funcs:
        return None                      # script plano: no hay vecindad que dar
    tramos = []
    for ln in objetivo:
        dentro = [f for f in funcs if f[1] <= ln <= f[2]]
        if not dentro:
            return None
        nom, a, b = min(dentro, key=lambda x: x[2] - x[1])
        tramos.append((a - MARGEN, b, nom))
    return _funde(tramos, total) if tramos else None


# --- JavaScript, TypeScript y React ------------------------------------------
#
# En React casi ninguna funcion se escribe con `function`, sino
# `const loQueSea = useCallback((a) => {`, o sea que tras el `=` viene un identificador.
# Una regla que exija `function` o `(` detras del `=` no ve ningun useCallback, que son
# justo los que se editan.
#
# DOS AGUJEROS QUE HAY QUE EVITAR, y los dos van hacia el lado inseguro: acotan de
# MENOS, que es el unico error que un acotador no puede permitirse (no avisa de nada,
# solo permite):
#
#   1. "contiene =>" da por funcion a un valor. `const node =
#      proj2.nodes.find(n => n.id === selNode.id);` no define una funcion: la flecha va
#      dentro del `find`. El tramo que sale cierra con la llave de otro bloque, y
#      autorizaria a editar viendo ocho lineas de un handler de cien. Arreglo: la
#      flecha cuenta SOLO al raso, a profundidad cero de parentesis.
#   2. El conteo de llaves tiene que quitar los comentarios de bloque y las cadenas.
#      Una llave dentro de un /* */ corre el final del bloque.
#
# Y un control mas: si el bloque elegido no cierra sus llaves, se DESCARTA el simbolo.
# Sin AST no hay certeza del final, asi que un final que no cuadra se convierte en "no
# hay vecindad" (fichero entero) en vez de en un tramo corto y mentiroso. Ante la duda,
# None.

_JS_CABEZA = re.compile(
    r"^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?(?:"
    r"function\s*\*?\s+([A-Za-z_$][\w$]*)"
    r"|class\s+([A-Za-z_$][\w$]*)"
    r"|(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(.*)$"
    r")")

# Un envoltorio de los que devuelven una funcion: useCallback, memo, forwardRef,
# observer. Se acepta cualquier identificador con parentesis, pero solo si la linea
# ademas queda abierta: la flecha viene en la linea de abajo.
_JS_ENVOLTORIO = re.compile(r"^(?:async\s*)?[A-Za-z_$][\w$.]*\s*\(")


def _sin_ruido(linea):
    """La linea sin comentario de fin de linea ni literales de texto.

    Vale para mirar una linea suelta. Para contar llaves a lo largo de un fichero se
    usa `_apaga_ruido`, que lleva el estado de una linea a la siguiente.
    """
    linea = re.sub(r"//.*$", "", linea)
    return re.sub(r"'[^']*'|\"[^\"]*\"|`[^`]*`", "", linea)


def _apaga_ruido(lineas):
    """Las lineas sin comentarios ni cadenas, de una pasada y con estado.

    UNA PASADA Y EN ESTE ORDEN, y no es un capricho: quitar los bloques /* */ antes
    que los // se come el fichero. Un comentario de linea como este:

        // gates /admin/* by role

    lleva un `/*` DENTRO. Apagando bloques primero, se abre uno falso que no cierra
    hasta muchas lineas mas abajo, se pierden las llaves de cierre y una funcion
    exportada de verdad se cae del indice. Falla hacia el lado seguro (se lee el
    fichero entero) pero pierde señal.

    Los backticks llevan estado entre lineas porque un template literal si es
    multilinea. Las comillas simples y dobles no cruzan linea en JavaScript.
    """
    fuera = []
    bloque = False
    plantilla = False
    for l in lineas:
        limpio = []
        i, n = 0, len(l)
        while i < n:
            if bloque:
                j = l.find("*/", i)
                if j < 0:
                    break
                bloque = False
                i = j + 2
                continue
            if plantilla:
                j = l.find("`", i)
                if j < 0:
                    break
                plantilla = False
                i = j + 1
                continue
            c = l[i]
            if c == "/" and i + 1 < n and l[i + 1] == "/":
                break                     # comentario de linea: se acaba aqui
            if c == "/" and i + 1 < n and l[i + 1] == "*":
                bloque = True
                i += 2
                continue
            if c == "`":
                plantilla = True
                i += 1
                continue
            if c in "'\"":
                j = i + 1
                while j < n and l[j] != c:
                    j += 2 if l[j] == "\\" else 1
                i = j + 1
                continue
            limpio.append(c)
            i += 1
        fuera.append("".join(limpio))
    return fuera


def _flecha_al_raso(cola):
    """True si hay un `=>` a profundidad cero de parentesis, corchetes y llaves.

    `const f = (a, b) => {` la tiene al raso: es una funcion.
    `const n = p.nodes.find(x => x.id === id);` la tiene DENTRO del find: es un valor,
    y darla por funcion acota de menos. Ese es el caso 1 del comentario de arriba.
    """
    prof = 0
    i = 0
    cola = _sin_ruido(cola)
    while i < len(cola):
        c = cola[i]
        if c in "([{":
            prof += 1
        elif c in ")]}":
            prof -= 1
        elif c == "=" and cola[i:i + 2] == "=>" and prof <= 0:
            return True
        i += 1
    return False


def _define_funcion(cola):
    """Lo que hay tras el `=`, ¿define una funcion o es un valor cualquiera?

    Se pide una señal explicita. Aceptar cualquier `= algo(` meteria
    `const rect = el.getBoundingClientRect()`, que es un valor y no merece su tramo.
    """
    cola = re.sub(r"//.*$", "", cola).strip()
    if not cola:
        return False
    if cola.startswith("function") or cola.startswith("async function"):
        return True
    if _flecha_al_raso(cola):
        return True
    if _JS_ENVOLTORIO.match(cola) and cola.endswith(("(", "{", ",")):
        return True                  # `= useCallback(` y la flecha en la linea de abajo
    return False


def _simbolos_js(lineas):
    """[(nombre, ini, fin)] de las funciones y clases que cierran bien sus llaves."""
    limpio = _apaga_ruido(lineas)
    fuera = []
    for i, l in enumerate(lineas, 1):
        m = _JS_CABEZA.match(l)
        if not m:
            continue
        if m.group(3) and not _define_funcion(m.group(4) or ""):
            continue                 # `const ancho = 12` no es un simbolo que acotar
        nombre = m.group(1) or m.group(2) or m.group(3)
        prof, visto, fin = 0, False, None
        for j in range(i - 1, len(limpio)):
            prof += limpio[j].count("{") - limpio[j].count("}")
            if "{" in limpio[j]:
                visto = True
            if visto and prof <= 0:
                fin = j + 1
                break
        # prof < 0 significa que se cerro una llave que abrio otro: el recuento no
        # cuadra y el final no es de fiar. Se tira el simbolo entero.
        if fin and prof == 0:
            fuera.append((nombre, i, fin))
    return fuera


def de_javascript(texto, objetivo, total):
    """El simbolo mas interno que contiene la edicion, mas quien usa su nombre.

    Los usos van por expresion regular de palabra entera, no por AST: aqui no hay
    arbol. Sobra de mas a proposito, porque un uso de sobra hace leer dos lineas y un
    uso perdido deja editar a ciegas lo que se rompe.
    """
    lineas = texto.split("\n")
    simbolos = _simbolos_js(lineas)
    if not simbolos:
        return None
    tramos, nombres = [], set()
    for ln in objetivo:
        dentro = [s for s in simbolos if s[1] <= ln <= s[2]]
        if not dentro:
            return None              # fuera de toda funcion: no hay vecindad que dar
        nom, a, b = min(dentro, key=lambda s: s[2] - s[1])   # el mas interno
        tramos.append((a - MARGEN, b, nom))
        nombres.add(nom)
    for nom in nombres:
        patron = re.compile(r"\b%s\b" % re.escape(nom))
        for i, l in enumerate(lineas, 1):
            if not patron.search(_sin_ruido(l)):
                continue
            if any(a <= i <= b for a, b, _ in tramos):
                continue
            tramos.append((i - 2, i + 2, "usa " + nom))
    return _funde(tramos, total)


# --- Markdown ----------------------------------------------------------------

def de_markdown(texto, objetivo, total):
    """La seccion entre encabezados que contiene la edicion.

    Se salta lo que va dentro de un bloque ``` para no partir por una almohadilla que
    es un comentario de codigo. Y siempre se añade el tramo 1..N del principio: en un
    markdown la cabecera dice de que va el documento.
    """
    lineas = texto.splitlines()
    cortes, dentro_bloque = [], False
    for i, l in enumerate(lineas, 1):
        if l.lstrip().startswith("```"):
            dentro_bloque = not dentro_bloque
            continue
        if not dentro_bloque and re.match(r"^#{1,6}\s+\S", l):
            cortes.append(i)
    if not cortes:
        return None
    tramos = [(1, min(cortes[0] + 2, total), "cabecera")]
    for ln in objetivo:
        anteriores = [c for c in cortes if c <= ln]
        ini = anteriores[-1] if anteriores else 1
        siguientes = [c for c in cortes if c > ln]
        fin = (siguientes[0] - 1) if siguientes else total
        tramos.append((ini, fin, lineas[ini - 1].strip("# ").strip()[:40]))
    return _funde(tramos, total)


# --- La puerta ---------------------------------------------------------------

def calcula(ruta, texto, agujas):
    """(tramos, motivo). `tramos` None = no hay vecindad y hay que leerlo entero.

    `agujas` son los old_string de la edicion. Sin ellos —un Write, un Edit sin
    old_string— no hay nada que localizar y se devuelve None: Write pisa el fichero
    entero, asi que exigirlo entero es lo correcto.
    """
    if not agujas:
        return None, u"no hay old_string que localizar"
    total = texto.count("\n") + 1
    objetivo = []
    for a in agujas:
        for ini, fin in _lineas_de(texto, a):
            objetivo.append(ini)
            if fin != ini:
                objetivo.append(fin)
    if not objetivo:
        return None, u"tu old_string no aparece en el fichero"

    ext = os.path.splitext(ruta)[1].lower()
    if ext == ".py":
        t = de_python(texto, objetivo, total)
        fuente = u"AST de Python"
    elif ext in (".ps1", ".psm1"):
        t = de_powershell(ruta, objetivo, total)
        fuente = u"parser de PowerShell"
    elif ext in (".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx"):
        t = de_javascript(texto, objetivo, total)
        fuente = u"simbolos de JavaScript"
    elif ext in (".md", ".markdown"):
        t = de_markdown(texto, objetivo, total)
        fuente = u"secciones del markdown"
    else:
        return None, u"de %s no se calcular la vecindad" % (ext or u"ese tipo")

    if not t:
        return None, u"el %s no da vecindad aqui" % fuente
    # Si la vecindad se come casi el fichero, no ahorra nada y confunde: mejor decir
    # que se lea entero, que ademas es mas seguro.
    cubierto = sum(b - a + 1 for a, b, _ in t)
    if cubierto >= total * 0.8:
        return None, u"la vecindad cubre el %d %% del fichero" % (100 * cubierto // total)
    return t, fuente


def como_leerlo(ruta, tramos):
    """Las lineas de Read que hay que copiar, tal cual."""
    nombre = os.path.basename(ruta)
    fuera = []
    for ini, fin, et in tramos:
        fuera.append(u"  Read(%s, offset=%d, limit=%d)   <- %s"
                     % (nombre, ini, fin - ini + 1, et))
    return u"\n".join(fuera)


# --- Banco -------------------------------------------------------------------

def prueba():
    ok = total = 0

    def caso(que, cierto):
        nonlocal ok, total
        total += 1
        ok += bool(cierto)
        print("  %-52s %s" % (que, "OK" if cierto else "FALLA"))

    PY = (
        "import os\n"                                    # 1
        "\n"
        "CONS = 3\n"
        "\n"
        "def alfa(x):\n"                                 # 5
        "    return x + 1\n"
        "\n"
        "def beta(y):\n"                                 # 8
        "    z = alfa(y)\n"                              # 9  <- llama a alfa
        "    return z * 2\n"
        "\n"
        "class C:\n"                                     # 12
        "    def metodo(self):\n"                        # 13
        "        return beta(1)\n"                       # 14 <- llama a beta
    )
    t, _ = calcula("x.py", PY, ["return x + 1"])
    caso("python: coge la funcion que contiene la edicion",
         t and any(a <= 5 <= b for a, b, _ in t))
    caso("python: y tambien quien la llama (linea 9)",
         t and any(a <= 9 <= b for a, b, _ in t))

    # CASO CONGELADO: un old_string que acaba en "\n" y es la ULTIMA linea
    # de la funcion. Contando los saltos de la aguja, el final caia una linea mas
    # abajo —fuera de la funcion— y se perdia la vecindad entera.
    tN, _ = calcula("x.py", PY, ["    return x + 1\n"])
    caso("un old_string acabado en salto no se sale de la funcion",
         tN is not None and any(a <= 5 <= b for a, b, _ in tN))

    t2, _ = calcula("x.py", PY, ["return beta(1)"])
    caso("python: en un metodo coge el metodo, no la clase entera",
         t2 and not any(a <= 12 and b >= 15 for a, b, _ in t2))

    # Una constante de modulo SI es zona. Se prueba con una lista
    # larga, porque en el fichero corto de arriba `CONS = 3` cubriria mas del 80 %.
    LISTA = ("import os\n" + "".join("# relleno %d\n" % i for i in range(1, 80))
             + "TABLA = [\n" + "".join("    ('fila %d',),\n" % i for i in range(1, 30))
             + "]\n" + "".join("# mas relleno %d\n" % i for i in range(1, 80))
             + "def usa():\n    return TABLA[0]\n")
    t3, m3 = calcula("x.py", LISTA, ["    ('fila 29',),\n"])
    caso("python: una constante de modulo SI es zona", t3 is not None)
    caso("python: y trae a quien usa el nombre",
         t3 and any(et.startswith("llama a TABLA") or "TABLA" in et for _a, _b, et in t3))

    # UN FICHERO QUE ES UNA SOLA CONSTANTE GIGANTE, la forma de un fichero de datos. Sin
    # el descenso al elemento, la zona es la constante entera -> 98 % -> sin vecindad.
    fichas = "".join(
        "    dict(id=\"f%d\", tipo=\"medido\",\n"
        "         titulo=u\"titulo %d\",\n"
        "         porque=u\"porque %d\",\n"
        "         dato=u\"dato %d\", dudas=[]),\n" % (i, i, i, i)
        for i in range(1, 120))
    DATOS = ("import os\n\nT = [\n" + fichas + "]\n\n"
             "def escribe():\n    return T\n")
    aguja_f = ("    dict(id=\"f60\", tipo=\"medido\",\n"
               "         titulo=u\"titulo 60\",\n"
               "         porque=u\"porque 60\",\n"
               "         dato=u\"dato 60\", dudas=[]),\n")
    tD, mD = calcula("datos.py", DATOS, [aguja_f])
    cubD = sum(b - a + 1 for a, b, _ in tD) if tD else 0
    totD = DATOS.count("\n") + 1
    caso("una constante gigante da vecindad por ELEMENTO", tD is not None)
    caso("y el elemento no se come el fichero (%d de %d lineas)" % (cubD, totD),
         bool(tD) and cubD < totD * 0.4)
    lnf = DATOS[:DATOS.find(aguja_f)].count("\n") + 1
    caso("la zona contiene la ficha editada",
         bool(tD) and any(a <= lnf and b >= lnf + 3 for a, b, _ in tD))
    caso("y trae la cabeza de la constante",
         bool(tD) and any(a <= 3 <= b for a, b, _ in tD))

    # CONTROL del buscador de usos: un nombre que aparece DENTRO de una cadena no es
    # un uso. Una `T` de una letra aparece mucho en la prosa de las cadenas.
    PROSA = ("import os\n" + "".join("# r%d\n" % i for i in range(1, 40))
             + "T = [\n" + "".join("    (u\"la T de esta frase no usa T\",),\n"
                                   for _ in range(1, 30))
             + "]\n" + "".join("# r%d\n" % i for i in range(1, 40))
             + "def escribe():\n    return T\n")
    tP, _ = calcula("x.py", PROSA, ["    (u\"la T de esta frase no usa T\",),\n"])
    caso("una T dentro de una cadena no cuenta como uso",
         bool(tP) and sum(1 for _a, _b, et in tP if "usa T" in et) <= 1)

    # CONTROL NEGATIVO del descenso: si la constante NO es un contenedor con
    # elementos, se queda entera como antes. Sin esto, "descender siempre" recortaria
    # zonas que si hacen falta.
    TEXTO = ("import os\n" + "".join("# r%d\n" % i for i in range(1, 60))
             + "PLANTILLA = (\n" + "".join("    u\"linea %d\\n\"\n" % i
                                           for i in range(1, 40))
             + ")\n" + "".join("# r%d\n" % i for i in range(1, 60))
             + "def usa():\n    return PLANTILLA\n")
    tT, _ = calcula("x.py", TEXTO, ["    u\"linea 20\\n\"\n"])
    caso("una constante que no es contenedor se queda entera",
         bool(tT) and any(b - a > 35 for a, b, _ in tT))

    # --- El primer nivel entero, no solo la asignacion con nombre ----------------
    #
    # `areas, n = [], 0` es una asignacion a TUPLA, asi que el destino no es un
    # `ast.Name`. Igual un `if`, un `for` o un `with` de primer nivel. Se pide relleno
    # a los lados para que la zona no pase del 80 % y el caso mida lo que dice medir.
    RELLENO = "".join("# r%d\n" % i for i in range(1, 60))
    NIVEL = ("import os\n" + RELLENO                       # 1, luego 2..60
             + "areas, n = [], 0\n"                        # 61
             + RELLENO
             + "if os.sep:\n"                              # 121
             + "    total = 1\n"                           # 122
             + "    for fila in range(3):\n"               # 123
             + "        total += fila\n"                   # 124
             + RELLENO
             + "def usa():\n"
             + "    return areas, total\n")
    tA, mA = calcula("x.py", NIVEL, ["areas, n = [], 0\n"])
    caso("python: una asignacion a TUPLA de primer nivel es zona", tA is not None)
    caso("python: y la zona contiene su linea (61)",
         bool(tA) and any(a <= 61 <= b for a, b, _ in tA))
    caso("python: y trae a quien usa `areas` (return de usa)",
         bool(tA) and any("usa areas" in et or "areas" in et for _a, _b, et in tA))
    tB, mB = calcula("x.py", NIVEL, ["        total += fila\n"])
    caso("python: un bloque `if` de primer nivel es zona", tB is not None)
    caso("python: y el bloque entero, no la linea suelta (121-124)",
         bool(tB) and any(a <= 121 and b >= 124 for a, b, _ in tB))

    # CONTROL DE LAXITUD 1: un import NO es zona. Su vecindad es el fichero entero por
    # definicion —cambia lo que ve cada linea—, y darle tramo dejaria editarlo habiendo
    # leido siete lineas. Este es el caso que ya estaba y no se toca.
    t3b, m3b = calcula("x.py", PY, ["import os"])
    caso("python: un import de primer nivel -> sin vecindad", t3b is None)
    tI, _ = calcula("x.py", NIVEL, ["import os\n"])
    caso("python: y tampoco en un fichero grande", tI is None)

    # CONTROL DE LAXITUD 2: una sentencia que no ata ningun nombre tampoco es zona.
    # Sin este filtro, "todo es zona": bastaria una llamada suelta para autorizar la
    # edicion viendo tres lineas, y el freno dejaria de acotar nada.
    SUELTA = ("import os\n" + RELLENO + "print(os.sep)\n" + RELLENO
              + "def usa():\n    return 1\n")
    tS, mS = calcula("x.py", SUELTA, ["print(os.sep)\n"])
    caso("python: una llamada suelta no ata nada -> sin vecindad", tS is None)

    t4, m4 = calcula("x.py", PY, ["esto no esta en el fichero"])
    caso("old_string que no aparece -> sin vecindad, y lo dice",
         t4 is None and "no aparece" in m4)

    t5, _ = calcula("x.py", PY, [])
    caso("sin old_string (un Write) -> sin vecindad", t5 is None)

    t6, _ = calcula("x.py", "def a(:\n  roto(\n", ["roto("])
    caso("python que no compila -> sin vecindad, sin reventar", t6 is None)

    MD = (
        "# Titulo\n"                                     # 1
        "intro\n"
        "\n"
        "## Uno\n"                                       # 4
        "texto de uno\n"                                 # 5
        "\n"
        "```\n"                                          # 7
        "# esto es codigo, no un encabezado\n"           # 8
        "```\n"                                          # 9
        "\n"
        "## Dos\n"                                       # 11
        "texto de dos\n"                                 # 12
    )
    t7, _ = calcula("x.md", MD, ["texto de dos"])
    caso("markdown: coge la seccion de la edicion",
         t7 and any(a <= 11 <= b for a, b, _ in t7))
    caso("markdown: y NO se trae la seccion de al lado",
         t7 and not any(a <= 5 <= b for a, b, _ in t7))
    caso("markdown: siempre trae la cabecera",
         t7 and any(a == 1 for a, b, _ in t7))
    t8, _ = calcula("x.md", MD, ["texto de uno"])
    caso("markdown: la almohadilla dentro de ``` no corta seccion",
         t8 and any(a <= 8 <= b for a, b, _ in t8))

    # Un fichero donde la vecindad seria casi todo: no se ofrece.
    # Con un fichero de 2 lineas no saltaria: total=3 y cubierto=2 dan el 66 %, por
    # debajo del umbral. Aqui la funcion ocupa 10 de 12 lineas.
    CHICO = "x = 1\n" + "def f():\n" + "".join("    a%d = %d\n" % (i, i)
                                               for i in range(1, 9)) + "    return 1\n"
    t9, m9 = calcula("x.py", CHICO, ["return 1"])
    caso("si la vecindad cubre casi el fichero -> mejor entero",
         t9 is None and "%" in m9)

    caso("de una extension desconocida no se inventa nada",
         calcula("x.txt", "hola\n", ["hola"])[0] is None)

    # PowerShell, contra un fichero con funciones y contra uno plano. Necesita
    # `powershell` o `pwsh` en el PATH; sin ellos los dos casos no corren y lo dice.
    if shutil.which("powershell") or shutil.which("pwsh"):
        import tempfile
        tmp = tempfile.mkdtemp(prefix="prueba_vecindad_")
        try:
            con = os.path.join(tmp, "con_funciones.ps1")
            txt = ("".join("# relleno %d\n" % i for i in range(1, 30))
                   + "function Uno {\n    param($a)\n    return $a + 1\n}\n"
                   + "".join("# mas relleno %d\n" % i for i in range(1, 30))
                   + "function Dos {\n    return Uno 2\n}\n")
            with io.open(con, "w", encoding="utf-8") as f:
                f.write(txt)
            tp, _ = calcula(con, txt, ["    return $a + 1\n"])
            caso("powershell con funciones: da vecindad", tp is not None)
            pla = os.path.join(tmp, "plano.ps1")
            txt = "".join("Write-Host %d\n" % i for i in range(1, 40))
            with io.open(pla, "w", encoding="utf-8") as f:
                f.write(txt)
            tq, _ = calcula(pla, txt, ["Write-Host 20\n"])
            caso("powershell plano: sin vecindad, se lee entero", tq is None)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    else:
        print("  (sin powershell ni pwsh en el PATH: los casos de PowerShell no corren)")

    # --- JavaScript y React --------------------------------------------------
    # Sin esta rama, de un .jsx no habria vecindad y el freno pediria el fichero
    # entero.
    JSX = (
        "import React from 'react';\n"                          # 1
        "\n"
        "const MARGEN = 12;\n"                                  # 3
        "\n"
        "export default function Lienzo({ id }) {\n"            # 5
        "  const [x, setX] = React.useState(0);\n"              # 6
        "\n"
        "  const mueve = useCallback((dx) => {\n"               # 8
        "    const rect = el.getBoundingClientRect();\n"        # 9
        "    setX(dx + rect.left);\n"                           # 10
        "  }, [setX]);\n"                                       # 11
        "\n"
        "  const borra = useCallback(() => {\n"                 # 13
        "    actualiza((p) => {\n"                              # 14
        "      const nodo = p.nodes.find(n => n.id === id);\n"   # 15  <- NO es funcion
        "      if (nodo) nodo.mesh = null;\n"                    # 16
        "    });\n"                                             # 17
        "  }, [id]);\n"                                         # 18
        "\n"
        "  return <div onClick={mueve}>{x}</div>;\n"            # 20
        "}\n"                                                   # 21
    )
    tJ, mJ = calcula("v.jsx", JSX, ["    setX(dx + rect.left);\n"])
    caso("jsx: un useCallback da vecindad",
         tJ is not None and any(a <= 8 and b >= 11 for a, b, _ in tJ))
    caso("jsx: coge el handler, no el componente entero",
         bool(tJ) and not any(a <= 5 and b >= 21 for a, b, _ in tJ))
    caso("jsx: y trae quien lo usa (linea 20)",
         bool(tJ) and any(a <= 20 <= b for a, b, _ in tJ))

    # CONTROL DE LAXITUD: un valor no es un simbolo que acotar.
    caso("jsx: `const rect = el.getBounding...()` no es simbolo",
         not any(n == "rect" for n, _a, _b in _simbolos_js(JSX.split("\n"))))

    # CASO CONGELADO: el agujero 1 del comentario de JavaScript.
    # `const nodo = p.nodes.find(n => n.id === id)` NO define una funcion: la flecha
    # va dentro del find. Darla por buena partia el handler y autorizaba a editar la
    # linea 16 viendo tres lineas de una funcion de seis. Acotar de menos no avisa:
    # permite. Si este caso se cae, el acotador ha vuelto a ser laxo.
    caso("jsx: una flecha DENTRO de un find() no declara funcion",
         not any(n == "nodo" for n, _a, _b in _simbolos_js(JSX.split("\n"))))
    tF, _ = calcula("v.jsx", JSX, ["      if (nodo) nodo.mesh = null;\n"])
    caso("jsx: y por eso la edicion de dentro coge `borra` entera",
         tF is not None and any(a <= 13 and b >= 18 for a, b, _ in tF))

    # CASO CONGELADO 2: un comentario de bloque con una llave dentro no corre el
    # final del simbolo.
    BLOQ = (
        "function uno() {\n"                                    # 1
        "  /* ojo: aqui hay una llave } de adorno */\n"         # 2
        "  return 1;\n"                                         # 3
        "}\n"                                                   # 4
        "\n"
        "function dos() {\n"                                    # 6
        "  return 2;\n"                                         # 7
        "}\n"                                                   # 8
    )
    sB = _simbolos_js(BLOQ.split("\n"))
    caso("jsx: una llave dentro de /* */ no cierra el bloque",
         ("uno", 1, 4) in sB and ("dos", 6, 8) in sB)

    # Y una llave dentro de una cadena tampoco.
    CAD = "function tres() {\n  const s = \"llave } de texto\";\n  return s;\n}\n"
    caso("jsx: una llave dentro de una cadena tampoco cierra",
         ("tres", 1, 4) in _simbolos_js(CAD.split("\n")))

    # CASO CONGELADO 3: un `/*` DENTRO de un comentario de linea no abre un bloque.
    # Si lo abriera, se perderian las llaves de cierre y una funcion exportada de
    # verdad se caeria del indice.
    RUTA = (
        "export function conRuta(a) {\n"                        # 1
        "  // gates /admin/* by role, and nada mas\n"           # 2
        "  return a;\n"                                         # 3
        "}\n"                                                   # 4
        "\n"
        "function despues() {\n"                                # 6
        "  return 2;\n"                                         # 7
        "}\n"                                                   # 8
    )
    sR = _simbolos_js(RUTA.split("\n"))
    caso("jsx: un /* dentro de un comentario // no abre bloque",
         ("conRuta", 1, 4) in sR and ("despues", 6, 8) in sR)

    # Un template literal multilinea con una llave dentro tampoco descuadra.
    PLA = ("function conPlantilla() {\n"
           "  const s = `abre { y sigue\n"
           "  en otra linea`;\n"
           "  return s;\n"
           "}\n")
    caso("jsx: una llave dentro de un template multilinea no cuenta",
         ("conPlantilla", 1, 5) in _simbolos_js(PLA.split("\n")))

    caso("jsx: una clase tambien es simbolo",
         any(n == "Mapa" for n, _a, _b in
             _simbolos_js("class Mapa {\n  ir() {\n    return 1;\n  }\n}\n".split("\n"))))

    # Fuera de toda funcion no hay vecindad: la constante de la linea 3.
    tK, _ = calcula("v.jsx", JSX, ["const MARGEN = 12;"])
    caso("jsx: una constante de modulo -> sin vecindad, se lee entero", tK is None)

    # Un bloque cuyas llaves no cuadran se DESCARTA, no se acota a ojo.
    ROTO = "function mal() {\n  if (a) {\n  return 1;\n"
    caso("jsx: si las llaves no cierran, el simbolo se tira",
         _simbolos_js(ROTO.split("\n")) == [])

    print("\n  %d de %d" % (ok, total))
    return 0 if ok == total else 1


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    sys.exit(prueba() if "--prueba" in sys.argv else 0)
