#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""repetidos.py - PreToolUse: para errores conocidos que se ven en la propia orden.

Una regla escrita no frena nada: un agente que ya cometio un error lo repite aunque la
regla este en sus instrucciones. Aqui cada error es un control con un numero fijo, y el
mensaje dice que escribir en su lugar. La idea viene de la skill `correct` de pstack.

Los controles, por su numero (el numero es solo un identificador estable):

   1  proceso largo lanzado por ssh: OpenSSH lo corta al cerrar la sesion
   3  tamano de un fichero que se esta escribiendo, leido de la entrada de directorio
  15  error silenciado y luego anunciado como hecho sin comprobarlo
  17  Windows PowerShell escribe JSON con BOM, o en ANSI si no lleva -Encoding
  20  tarea programada que lanza un .bat en la sesion del usuario: abre una consola
  22  ssh, scp, sftp o rsync a una IP de la red de casa, que el router puede cambiar
  27  $carpeta + 'nombre' sin separador: la ruta sale pegada
  28  cerrar procesos por nombre: se lleva a todos los que comparten ejecutable
  30  script Python que viaja en la orden y parchea con rutas de Windows mal escritas

Como funciona: `lee()` separa el texto en ordenes simples (comillas, tuberias, heredocs,
comentarios) y `todas()` entra en lo que va dentro de ssh, powershell -Command, bash -c y
cmd /c. Los controles miran el NOMBRE y los argumentos de cada orden, nunca texto suelto:
citar un error en un mensaje de commit no lo dispara. Tambien se miran los guiones .ps1,
.psm1, .sh, .bat y .cmd que se escriben con Write o Edit (solo lo que el cambio anade), y
la linea HostName de ~/.ssh/config.

Excepcion: un comentario  `permitido:<numero> motivo`  por cada caso. Queda en el registro.
Si el control falla por dentro, deja pasar y lo apunta: no es un hook de seguridad. Si
falla UN control, los demas siguen.

Fuera de alcance, a proposito: cerrar procesos filtrando por ruta o por CommandLine con la
ruta del programa (eso si distingue), `try {} catch {}` mudos y quien quiera esquivarlo.
El control 28 mira tambien CommandLine con el nombre del programa sin ruta, y el Python que
viaja en la orden (nombre_en_linea_de_orden). Un .py escrito con Write no se mira.

Banco: python -I prueba_repetidos.py
Registro: REPETIDOS_REGISTRO, o <estado>/repetidos.jsonl (ver rutas.py)
"""
import base64
import json
import os
import re
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rutas  # noqa: E402

REGISTRO = os.environ.get("REPETIDOS_REGISTRO") or rutas.estado("repetidos.jsonl")
I = re.IGNORECASE
TOPE = 200_000   # caracteres: lo que pase de ahi no se mira
DATOS = re.compile(r"\.(json|ndjson|jsonl|ya?ml|toml)$", I)
LOTE = re.compile(r"\.(bat|cmd)\b", I)
IP_CASA = re.compile(r"(?:^|@|=)192\.168\.\d+\.[\d$]")


class Orden:
    """Una orden simple y su sitio: de que tuberia viene (previa) y dentro de que parentesis esta (madre)."""

    def __init__(self, ps, pos, previa=None, madre=None, une=";"):
        self.pal, self.cita, self.sale, self.hijas = [], [], [], []
        self.ps, self.pos, self.previa, self.madre, self.une = ps, pos, previa, madre, une
        self.doc = self.var = self.cont = None
        self.subs, self.grupo = [], ()
        self.pwsh = self.llama = self.bucle = False

    @property
    def nombre(self):
        if not self.pal or (self.ps and self.cita[0] and not self.llama):
            return ""
        return re.sub(r"\.exe$", "", re.split(r"[\\/]", self.pal[0])[-1].lower())

    def valor(self, *params):
        """Valor de un parametro de PowerShell: -Param valor, -Param:valor o abreviado."""
        for i, p in enumerate(self.pal):
            m = None if self.cita[i] else re.match(r"-([a-z]+)(?::(.*))?$", p, I | re.S)
            if m and any(q.startswith(m.group(1).lower()) for q in params):
                return m.group(2) if m.group(2) else (self.pal[i + 1] if i + 1 < len(self.pal) else "")
        return None

    def sueltos(self):
        """Argumentos que no son un parametro ni su valor."""
        v, i = [], 1
        while i < len(self.pal):
            p = self.pal[i]
            if not self.cita[i] and re.match(r"-[a-z]", p, I):
                i += 1 if ":" in p or re.match(r"-(force|append|nonewline|noclobber|raw|passthru|confirm|whatif|recurse)$", p, I) else 2
                continue
            v.append(p)
            i += 1
        return v

    def origen(self):
        """Lo que le llega: anteriores en su tuberia y en la de los bloques que la contienen."""
        v, o = [], self
        while o is not None and len(v) < 40:
            p = o.previa
            while p is not None and len(v) < 40:
                v.append(p)
                p = p.previa
            o = o.madre
        return v

    def quita(self, n):
        del self.pal[:n], self.cita[:n]

    def __str__(self):
        return " ".join(self.pal + ["%s>%s" % (s[0], s[1]) for s in self.sale])


# ---------------------------------------------------------------- leer
def lee(t, ps):
    """Separa el texto en ordenes simples, en orden de aparicion. Una sola pasada."""
    sale, pila, pend = [], [], []
    esc = "`" if ps else "\\"
    o = Orden(ps, 0)
    b, cita, i, n = None, False, 0, len(t)

    def palabra():
        nonlocal b, cita
        if b is not None:
            o.pal.append("".join(b))
            o.cita.append(cita)
        b, cita = None, False

    def nueva(previa=None, une=";"):
        nonlocal o
        palabra()
        if o.pal or o.sale or o.hijas or o.subs:
            sale.append(o)
        madre = pila[-1][0] if pila else None
        o = Orden(ps, i, previa, madre, une)
        if madre:
            madre.hijas.append(o)

    while i < n:
        c, d = t[i], t[i:i + 2]
        if c == esc and i + 1 < n:
            salto = 2 if t[i + 1] == "\n" else 3 if t[i + 1:i + 3] == "\r\n" else 0
            if salto:
                i += salto
                continue
            # en bash la barra escapa; si lo siguiente es una letra suele ser una ruta de Windows: se conserva
            b = (b if b is not None else []) + ([t[i + 1]] if ps or not t[i + 1].isalnum() else ["\\", t[i + 1]])
            i += 2
            continue
        if ps and d in ("@'", '@"'):
            fin = t.find("\n" + d[1] + "@", i)
            fin = n if fin < 0 else fin
            b, cita = [t[i + 2:fin]], True
            i = fin + 3
            continue
        if ps and d == "<#":
            fin = t.find("#>", i)
            i = n if fin < 0 else fin + 2
            continue
        if c in "'\"":
            if b is None:
                b, cita = [], True
            i += 1
            while i < n:
                if t[i] == c:
                    if ps and t[i:i + 2] == c + c:
                        b.append(c)
                        i += 2
                        continue
                    break
                if c == '"' and t[i:i + 2] == "$(" and t[i + 2:i + 3] != "(":
                    k, hondo = i + 2, 1
                    while k < n and hondo:
                        hondo += {"(": 1, ")": -1}.get(t[k], 0)
                        k += 1
                    o.subs.append(t[i + 2:k - 1])
                    b.append(t[i:k])
                    i = k
                    continue
                if c == '"' and t[i] == esc and i + 1 < n and (ps or t[i + 1] in '"\\$`\n'):
                    i += 1
                b.append(t[i])
                i += 1
            i += 1
            continue
        if c == "#" and b is None:
            fin = t.find("\n", i)
            i = n if fin < 0 else fin
            continue
        if not ps and d == "<<" and t[i:i + 3] != "<<<":
            m = re.compile(r"<<-?\s*(['\"]?)([\w.-]+)\1").match(t, i)
            if m and len(pend) < 20:
                palabra()
                pend.append((m.group(2), o))
                i = m.end()
                continue
        if c == ">" or (not ps and d == "&>"):
            fd = "&" if c == "&" else ""
            i += len(fd)
            if b and "".join(b) in ("1", "2", "*"):
                fd, b = "".join(b), None
            palabra()
            m = re.compile(r">{1,2}\s*(&\d|'[^'\n]*'|\"[^\"\n]*\"|[^\s;|&()<>]*)").match(t, i)
            o.sale.append((fd, m.group(1).strip("'\"")))
            i = m.end()
            continue
        if c == "\n":
            i += 1
            palabra()
            for fin, duena in pend:
                m = re.compile(r"^[ \t]*%s[ \t]*\r?$" % re.escape(fin), re.M).search(t, i)
                duena.doc = t[i:m.start() if m else n]
                i = min(n, m.end() + 1) if m else n
            pend = []
            if o.pal or o.sale or o.hijas:  # si esta vacia, viene de | o && y la orden sigue en esta linea
                nueva()
            continue
        if d in ("&&", "||"):
            nueva(une=d)
            i += 2
            continue
        if c == "|":
            palabra()
            nueva(previa=o)
            i += 1
            continue
        if c == ";" or (c == "&" and not ps):
            nueva()
            i += 1
            continue
        if c == "&":
            o.llama = True
            i += 1
            continue
        if c == "$" and t[i + 1:i + 2] == "{":
            fin = t.find("}", i)
            fin = n if fin < 0 else fin
            b = (b if b is not None else []) + ["$", t[i + 2:fin]]
            i = fin + 1
            continue
        if c == "(" or (c == "{" and (ps or (b is None and t[i + 1:i + 2].isspace()))):
            if b and "".join(b) in ("$", "@"):
                b = None
            palabra()
            pila.append((o, c))
            o = Orden(ps, i, None, o)
            pila[-1][0].hijas.append(o)
            i += 1
            continue
        if c == ")" or (c == "}" and pila and pila[-1][1] == "{" and b is None) or (c == "}" and ps):
            palabra()
            if pila:
                if o.pal or o.sale or o.hijas:
                    sale.append(o)
                o = pila.pop()[0]
            i += 1
            continue
        if c.isspace():
            palabra()
            i += 1
            continue
        if b is None:
            b = []
        b.append(c)
        i += 1
    palabra()
    while pila:
        sale.append(o)
        o = pila.pop()[0]
    sale.append(o)
    return sorted((x for x in sale if x.pal or x.sale or x.hijas), key=lambda x: x.pos)


ENVOLTORIOS = {"sudo", "nohup", "time", "env", "exec", "builtin", "stdbuf", "winpty", "if", "then", "else", "elif", "do", "while", "until", "!", "return"}


def pela(o):
    """Quita asignaciones y envoltorios para que el nombre sea el de la orden que de verdad actua."""
    while o.pal:
        m = re.match(r"\$(?:\w+:)?(\w+)(?:=(.*))?$", o.pal[0], re.S) if o.ps and not o.cita[0] else None
        if m and (m.group(2) is not None or o.pal[1:2] in (["="], ["in"])):
            o.var = m.group(1).lower()
            if m.group(2):
                o.pal[0] = m.group(2)
                return
            o.quita(1 if m.group(2) is not None else 2)
            return
        m = re.match(r"(\w+)=(.*)$", o.pal[0], re.S) if not o.ps else None
        if m:
            if len(o.pal) == 1:
                o.var, o.pal[0] = m.group(1).lower(), m.group(2)
                return
            o.quita(1)
            continue
        nombre = o.nombre
        if nombre in ("for", "while", "until"):
            o.bucle = True
        if nombre == "for" and o.pal[2:3] == ["in"]:
            o.var, o.pal, o.cita = o.pal[1].lower(), [" ".join(o.pal[3:])], [True]
            return
        if nombre in ENVOLTORIOS:
            o.quita(1)
        elif nombre in ("timeout", "xargs"):
            o.quita(1)
            while o.pal and o.pal[0].startswith("-"):
                o.quita(2 if re.match(r"-[skIdLnPE]$", o.pal[0]) else 1)
            if nombre == "timeout":
                o.quita(1)
        else:
            return


def sin_valor(pal, con_valor):
    """Operandos de una orden de estilo unix, saltando las opciones y sus valores."""
    v, i = [], 1
    while i < len(pal):
        p = pal[i]
        if p.startswith("-") and len(p) > 1 and not v:
            i += 2 if p[-1] in con_valor and not re.match(r"-[%s]." % con_valor, p) else 1
            continue
        v.append((i, p))
        i += 1
    return v


def dentro(o):
    """Textos que esta orden ejecuta en otra consola: [(texto, es_powershell, es_pwsh)]."""
    nombre, p, v = o.nombre, o.pal, [(x, o.ps, o.pwsh) for x in o.subs]
    if nombre == "ssh":
        op = sin_valor(p, "BbcDEeFIiJLlmOopQRSWw")
        remoto = " ".join(p[op[0][0] + 1:]) if op else ""
        if remoto:
            v.append((remoto, False, False))
        if o.doc and re.match(r"(bash|sh)\b|$", remoto):
            v.append((o.doc, False, False))
        elif o.doc and re.match(r"(powershell|pwsh)", remoto, I):
            v.append((o.doc, True, remoto.lower().startswith("pwsh")))
    elif nombre in ("powershell", "pwsh"):
        for i, x in enumerate(p[1:], 1):
            if re.match(r"-c(o(m(m(a(nd?)?)?)?)?)?$", x, I):
                v.append((" ".join(p[i + 1:]), True, nombre == "pwsh"))
                break
            if re.match(r"-(e|ec|enc\w*)$", x, I) and i + 1 < len(p):
                try:
                    v.append((base64.b64decode(p[i + 1], validate=True).decode("utf-16-le"), True, nombre == "pwsh"))
                except ValueError:
                    pass
                break
            if re.match(r"-f(i(le?)?)?$", x, I):
                break
            if not x.startswith("-") and not re.match(r"-(ex\w*|ep|w\w*|o\w*|inp\w*|v\w*)$", p[i - 1], I):
                v.append((" ".join(p[i:]), True, nombre == "pwsh"))
                break
    elif nombre in ("bash", "sh", "zsh"):
        for i, x in enumerate(p[1:], 1):
            if re.match(r"-\w*c$", x) and i + 1 < len(p):
                v.append((p[i + 1], False, False))
                break
        else:
            if o.doc and all(x.startswith("-") for x in p[1:]):
                v.append((o.doc, False, False))
    elif nombre == "cmd":
        for i, x in enumerate(p[1:], 1):
            if re.match(r"/{1,2}[ck]$", x, I):
                v.append((" ".join(p[i + 1:]), False, False))
                break
    cuerpo = o.doc or ("\n".join(p[1:]) if nombre in ("echo", "printf") else "")
    if cuerpo:
        for _, f in o.sale:
            if f.lower().endswith((".ps1", ".psm1")):
                v.append((cuerpo, True, False))
            elif f.lower().endswith((".sh", ".bat", ".cmd")):
                v.append((cuerpo, False, False))
    if o.doc and nombre == "cat" and o.madre is not None and not o.sale and re.search(r"\b(Get|Set|Stop|Start|New|Remove|Copy)-[A-Z]", o.doc):
        v.append((o.doc, True, False))
    return v


def todas(t, ps, pwsh=False, nivel=0, cont=None):
    """Todas las ordenes simples del texto, tambien las que van dentro de otra consola.
    Cada orden sabe que orden la contiene (cont) y con cuales comparte consola (grupo)."""
    v, grupo = [], lee(t[:TOPE], ps)
    for o in grupo:
        o.pwsh, o.cont, o.grupo = pwsh, cont, grupo
        pela(o)
        v.append(o)
        if nivel < 4:
            for texto, otra, siete in dentro(o):
                v.extend(todas(texto, otra, siete, nivel + 1, o))
    return v


# ---------------------------------------------------------------- controles: devuelven la lista de casos
def variables(v):
    return {o.var: o for o in v if o.var}


def pon(texto, va):
    """Sustituye $variable por su valor cuando se asigno en la misma orden."""
    def f(m):
        o = va.get(m.group(1).lower())
        return o.pal[0] if o and o.pal else m.group(0)
    return re.sub(r"\$(\w+)", f, texto)


def f17_bom(v, va):
    """Set-Content, Out-File, Add-Content o > de Windows PowerShell sobre un fichero de datos; o leerlo sin -Encoding y reescribirlo."""
    def ruta(f):
        de = va.get(f[1:].lower()) if f.startswith("$") else None
        return de.pal[-1] if de and de.nombre in ("join-path", "resolve-path") else pon(f, va)
    mal = []
    if any("writealltext" in x.lower() for o in v if o.ps for x in o.pal):
        mal = ["%s (sin -Encoding UTF8) ... WriteAllText" % o for o in v if o.ps and not o.pwsh and o.nombre in ("get-content", "gc")
               and o.valor("encoding") is None and DATOS.search(ruta(o.valor("path", "literalpath") or (o.sueltos() or [""])[0]))]
    for o in v:
        if not o.ps or o.pwsh:
            continue
        if any(fd in ("", "1", "*") and DATOS.search(pon(f, va)) for fd, f in o.sale):
            mal.append(str(o))
        elif o.nombre in ("set-content", "out-file", "add-content"):
            f = o.valor("path", "filepath", "literalpath") or (o.sueltos() or [""])[0]
            if f.startswith("-") or not f:  # -Path ($carpeta + "\\x.json")
                f = " ".join(x for h in o.hijas for x in h.pal)
            if DATOS.search(ruta(f)) and (o.valor("encoding") or "").lower() not in ("ascii", "utf8nobom", "byte"):
                mal.append(str(o))
    return mal


def f20_ventana(v, va):
    """Tarea programada que apunta a un .bat o .cmd en la sesion del usuario: abre una consola."""
    mal = []
    cuentas = [(o.valor("userid", "user") or "") + " " + (o.valor("logontype") or "") for o in v
               if o.nombre in ("new-scheduledtaskprincipal", "register-scheduledtask", "set-scheduledtask")]
    sin_sesion = re.search(r"\bsystem\b|local ?service|network ?service|s-1-5-(18|19|20)|serviceaccount|s4u|password", " ".join(cuentas), I)
    for o in v:
        if o.nombre == "schtasks":
            p = [x.lower().replace("//", "/") for x in o.pal]
            if not ({"/create", "/change"} & set(p)) or "/tr" not in p:
                continue
            que = pon(o.pal[p.index("/tr") + 1], va) if p.index("/tr") + 1 < len(p) else ""
            quien = p[p.index("/ru") + 1] if "/ru" in p[:-1] else ""
            if "/np" in p or ("/rp" in p and "/it" not in p) or re.search(r"system$|local ?service$|network ?service$|s-1-5-(18|19|20)$", quien):
                continue
            programa = (lee(que, False) or [None])[0]
        elif o.nombre == "new-scheduledtaskaction" and not sin_sesion:
            que = pon(o.valor("execute") or (o.sueltos() or [""])[0], va)
            programa = (lee('"%s"' % que, False) or [None])[0]
            que += " " + pon(o.valor("argument") or "", va)
        else:
            continue
        if programa and LOTE.search(que) and programa.nombre not in ("wscript", "pythonw", "conhost"):
            mal.append(str(o))
    return mal


def por_nombre(o):
    """Esta orden elige procesos por su nombre de ejecutable."""
    n = o.nombre
    if n in ("get-process", "gps", "ps") and o.ps:
        return bool(o.valor("name", "processname") or (o.valor("id") is None and o.sueltos()))
    if n in ("get-ciminstance", "get-wmiobject", "gcim", "gwmi"):
        return bool(re.search(r"\bname\s*(=|like)", str(o), I)) and not re.search(r"commandline|processid", str(o), I)
    if n in ("where-object", "where", "?"):
        return bool(re.search(r"\$_\.(process)?name\b|^\S+ (process)?name\b", str(o) + " " + " ".join(str(h) for h in o.hijas), I))
    return n in ("pgrep", "pidof") and "-P" not in o.pal


DISTINGUE = re.compile(r"\$_\.(path|executablepath|commandline|starttime|mainmodule|owningprocess|(process)?id\s+-(eq|in))\b|^(where-object|where|\?) (path|commandline|id|starttime)\b", I)


def distingue(o):
    """Algo en su camino separa procesos con el mismo ejecutable: ruta, linea de orden, PID o arranque."""
    cerca, x = list(o.origen()), o.madre
    while x is not None and len(cerca) < 80:
        cerca += [x] + x.hijas + [h for p in x.hijas for h in p.hijas]
        x = x.madre
    cerca += [h for p in cerca[:40] for h in p.hijas]
    return any(DISTINGUE.search(str(x)) for x in cerca)


PROGRAMA = re.compile(r"[\w-]+\.(?:py|pyw|ps1|bat|cmd|sh|js|mjs|exe|vbs)(?!\w)", I)
LINEA_ORDEN = re.compile(r"""commandline['"]?\s*(?:-[ci]?like|-[ci]?match|like|=)\s*['"]?([^'"\s}]+)""", I)
NOMBRE_EN = re.compile(r"""['"]([\w.*%-]+\.(?:py|pyw|ps1|bat|cmd|sh|js|mjs|exe|vbs))['"]\s+in\s+\S""", I)
CORTA = re.compile(r"\btaskkill\b|\bstop-process\b|\bspps\b|\.kill\(|\bterminate\b|\bos\.kill\(|\bkill\s+[-$\d]", I)
PID_ESCRITO = re.compile(r"taskkill\b[^\n;|&]*?/{1,2}pid\s+\d+\b|stop-process\s+(?:-id\s+)?\d+\b|os\.kill\(\s*\d+", I)
PID_CONOCIDO = re.compile(r"processid\s*(?:=|-eq|-in)\s*\d|\$_\.(?:process)?id\s+-(?:eq|in)\s+\d", I)


def nombre_en_linea_de_orden(v):
    """Elige procesos por el nombre de un programa dentro de su linea de orden, sin su ruta, y los corta.

    La linea de orden distingue si lleva la ruta del programa; su nombre solo, no. Ejemplo: dos agentes tienen
    cada uno su `con_turno.py`. Si uno corta su espera con `-like '*con_turno.py*'` o con `if 'con_turno.py' in c:`,
    se lleva tambien la espera del otro. Mira tambien el Python que viaja dentro de la orden. Una palabra sin
    extension ('*panel-watch*') no salta: aqui se mide solo la forma que falla. Un .py escrito con Write no se mira.
    """
    todo = "\n".join([str(o) for o in v] + [c for _, c in codigos_python(v)])[:TOPE]
    cortes = list(CORTA.finditer(todo))
    # Si todo corte va contra un PID escrito en la orden, el filtro por nombre solo mira, no elige a quien
    # cortar. Sin esta salida, el control saltaria en uno de cada diez avisos sin motivo.
    if not cortes or all(PID_ESCRITO.match(todo, k.start()) for k in cortes):
        return []
    mal = []
    for m in LINEA_ORDEN.finditer(todo):
        patron = m.group(1).replace("\\.", ".")  # en -match, con_turno\.py
        if not PROGRAMA.search(patron) or re.search(r"[\\/]", patron):  # con una barra ya lleva ruta: distingue
            continue
        if PID_CONOCIDO.search(todo[max(0, m.start() - 300):m.end() + 300]):  # comprueba que un PID conocido sigue siendo ese programa: bien hecho
            continue
        mal.append(m.group(0)[:120])
    mal += [m.group(0)[:120] for m in NOMBRE_EN.finditer(todo)]
    return list(dict.fromkeys(mal))


def f28_por_nombre(v, va):
    """Cerrar procesos por nombre: se lleva por delante a los que comparten ejecutable."""
    mal = []
    for o in v:
        n, p = o.nombre, [x.lower() for x in o.pal]
        if n == "taskkill":
            if any(re.match(r"[/-]{1,2}im$", x) for x in p) or re.search(r"imagename", str(o), I):
                mal.append(str(o))
        elif n in ("pkill", "killall"):
            con_puerto = n == "pkill" and re.search(r"-\w*f\b.*\b\d{4,5}\b", str(o))
            if not con_puerto and not any(re.match(r"-[PFg]$|--(parent|pidfile|pgroup)", x) for x in o.pal) and len(p) > 1:
                mal.append(str(o))
        elif n == "wmic":
            if re.search(r"\bprocess\b.*\bname\s*(=|like).*\b(delete|terminate)\b", str(o), I):
                mal.append(str(o))
        elif n in ("stop-process", "spps") or n == "kill" or (o.ps and any(re.search(r"\.kill$", x) for x in p)):
            de = o.origen() + o.hijas
            for x in o.pal[0 if not n or n[0] in "$." else 1:] + [y.pal[0] for y in o.origen() if y.pal]:
                m = re.match(r"\$(\w+)", x)
                if m and m.group(1).lower() in va:
                    a = va[m.group(1).lower()]
                    de += [a] + a.origen() + a.hijas + [w for w in v if a in w.origen()]
            if (o.ps and o.valor("name", "processname")) or re.search(r"\$\((pgrep|pidof)\b", str(o)) \
                    or (any(por_nombre(x) for x in de) and not distingue(o) and not any(DISTINGUE.search(str(h)) for x in de for h in [x] + x.hijas)):
                mal.append(" | ".join([str(x) for x in reversed(o.origen())] + [str(o)]) if o.origen() else str(o))
    return mal + nombre_en_linea_de_orden(v)


def f22_ip_fija(v, va):
    """ssh, scp, sftp o rsync a una IP de casa: la reparte el router y cambia."""
    con_valor = {"ssh": "BbcDEeFIiJLlmOopQRSWw", "scp": "cDFiJloPSX", "sftp": "BbcDFiJloPRSsX", "rsync": "efMT"}
    mal = []
    for o in v:
        if o.nombre not in con_valor:
            continue
        pal = [y for x in o.pal for y in (pon(x, va).split() if "$" in x else [x])]
        op = []
        for lista in (o.pal, pal):  # tal cual y con las variables puestas
            x = [x for _, x in sin_valor(lista, con_valor[o.nombre])]
            op += x[:1] if o.nombre in ("ssh", "sftp") else [y for y in x if ":" in y]
        op += [x for x in o.pal if re.match(r"(-o)?hostname=", x, I)]
        op += [pal[k + 1] for k, x in enumerate(pal[:-1]) if x == "-J"]
        for x in op:
            if IP_CASA.search(x):
                mal.append("%s %s" % (o.nombre, x.split(":")[0]))
                break
    return mal


ACTUA = {  # orden -> palabras que la anuncian como hecha
    r"copy-item|move-item|rename-item|cp|mv|scp|rsync|copy|move": r"copiad|movid|devuelt|renombrad|copied|moved",
    r"set-content": r"escrit|guardad|written|saved",
    r"stop-process|stop-service|kill|spps|taskkill": r"parad|muert|matad|detenid|terminad|killed|cerrad|limpi|apagad|stopped|cleaned",
    r"start-service|restart-service|start-process": r"arrancad|encendid|en marcha|reiniciad|lanzad|started",
    r"remove-item": r"borrad|eliminad|removed|deleted",
}
GENERICO = r"hech[oa]|ok|listo|done"
MIRA = set("""test-path get-process gps get-service get-nettcpconnection get-item gi get-childitem gci dir ls get-filehash get-content gc cat type
 test-netconnection tnc tasklist netstat curl invoke-webrequest iwr invoke-restmethod irm get-ciminstance gcim get-wmiobject compare-object
 cmp diff test [ [[ stat md5sum sha256sum head tail ps pgrep wc grep du file ss lsof sc where which query""".split())


def f15_silencio(v, va):
    """Accion con el error silenciado que luego se anuncia como hecha sin comprobarla."""
    mal, mudo, vistas = [], False, 0
    for k, a in enumerate(v):
        if a.var == "erroractionpreference":
            mudo = bool(a.pal) and a.pal[0].lower() in ("silentlycontinue", "ignore", "0")
        verbos = next((x for q, x in ACTUA.items() if re.match("(%s)$" % q, a.nombre)), None)
        if not verbos or vistas > 200:
            continue
        vistas += 1
        calla = (a.valor("erroraction", "ea") or "").lower() in ("silentlycontinue", "ignore", "0") or (mudo and a.ps) \
            or any(fd in ("2", "&", "*") and f.lower() in ("$null", "/dev/null", "nul") for fd, f in a.sale)
        if not calla:
            continue
        pegada, dice, mira = True, None, False
        for o in v[k + 1:k + 60]:
            if (o.nombre in MIRA and o.previa is None) or re.search(r"\$\?|\$LASTEXITCODE", str(o)):
                mira = True
                break
            habla = o.nombre in ("write-output", "write-host", "echo", "printf") or (o.ps and o.pal and o.cita[0] and not o.llama and not o.var)
            if habla and not dice and not (pegada and o.une == "&&"):
                m = re.search(r"(?<!no )(?<!not )\b(%s)" % (verbos + (r"|(?:%s)\b" % GENERICO if pegada and a.nombre != "remove-item" else "")), str(o), I)
                dice = str(o) if m else None
            if o.nombre not in ("start-sleep", "sleep", "out-null") and not (o.nombre == a.nombre):
                pegada = False
        if dice and not mira:
            mal.append("%s ... %s" % (a, dice))
    return mal


# ---------------------------------------------------------------- controles 1, 3, 30 y 27
def por_ssh(o):
    """La orden ssh que lleva esta orden a otra maquina, o None."""
    c, n = o.cont, 0
    while c is not None and n < 8:
        if c.nombre == "ssh":
            return c
        c, n = c.cont, n + 1
    return None


PESOS = re.compile(r"\.(safetensors|gguf|ckpt|pth|iso)\b", I)
BAJA = ("curl", "wget", "aria2c", "invoke-webrequest", "iwr", "start-bitstransfer")


def f1_largo_por_ssh(v, va):
    """Proceso largo lanzado por ssh: OpenSSH lo mata al cerrar la sesion (o al vencer el tiempo de la herramienta)."""
    mal = []
    for o in v:
        n = o.nombre
        if not n or por_ssh(o) is None:
            continue
        p = [x.lower() for x in o.pal]
        if n in ("start-process", "saps", "start-job") or (o.ps and n == "start"):
            espera = any(re.search(r"waitforexit|^wait-process$|^wait-job$|^receive-job$", x) for q in o.grupo[:2000] for x in [q.nombre] + [y.lower() for y in q.pal])
        if o.ps and n in ("start-process", "saps", "start"):
            suelto = o.valor("wait") is None and not espera
        elif n == "start" and not o.ps:  # start de cmd; abrir una direccion no es lanzar un proceso largo
            suelto = len(p) > 1 and not any(re.match(r"/{1,2}w(ait)?$|https?://", x) for x in p)
        elif n == "start-job":
            suelto = not espera
        elif n == "ollama":
            suelto = p[1:2] in (["create"], ["pull"])
        elif n in ("huggingface-cli", "hf"):
            suelto = "download" in p[1:3]
        elif n in BAJA:  # bajar pesos de un modelo; una consulta de cabeceras o con tope de tiempo no cuenta
            sonda = any(re.match(r"-[A-Za-z]*I[A-Za-z]*$|--head$|-m$|--max-time$", x) for x in o.pal[1:]) or (o.valor("method") or "").lower() == "head"
            guarda = n in ("curl", "wget", "aria2c") or o.valor("outfile", "destination") is not None
            suelto = guarda and not sonda and any(PESOS.search(pon(x, va)) for x in o.pal[1:])
        else:
            suelto = False
        if suelto:
            mal.append(str(o))
    return mal


LEE_TAM = ("get-item", "gi", "get-childitem", "gci", "ls", "dir")
PARCIAL = re.compile(r"\.(part|parcial|partial|crdownload|download|aria2|incomplete|tmp)(?![\w.])", I)
DUERME = ("start-sleep", "sleep")
BUCLES = ("for", "foreach", "foreach-object", "%", "while", "until", "do")


def tamano(o):
    """Esta orden lee el tamano de un fichero por su entrada de directorio: (Get-Item x).Length o ... | Select Length."""
    if not o.ps or o.nombre not in LEE_TAM or len(o.pal) < 2:
        return False
    if o.madre is not None and any(not c and re.match(r"\.length\b", x, I) for x, c in zip(o.madre.pal, o.madre.cita)):
        return True
    if any(x.lower() in ("-recurse", "-r", "-s", "-directory") for x in o.pal):
        return False  # sumar una carpeta entera es otra cosa
    return any(q.previa is o and q.nombre in ("select-object", "select", "foreach-object", "%") and re.search(r"(^| |,)length\b", str(q), I)
               for q in o.grupo)


def en_bucle_con_espera(o):
    """La orden se repite con una espera en medio: dentro de un bucle de PowerShell o de bash, a cualquier nivel."""
    x, n = o, 0
    while x is not None and n < 8:
        m, k = x.madre, 0
        while m is not None and k < 30:  # bloques { } de PowerShell
            if (m.bucle or m.nombre in BUCLES or (m.pal and m.pal[0].lower() in BUCLES)) and any(
                    q.nombre in DUERME and sube(q, m) for q in x.grupo):
                return True
            m, k = m.madre, k + 1
        if not x.ps:  # bash: while ...; do ...; done
            abre = [q.pos for q in x.grupo if q.bucle and q.pos <= x.pos]
            cierra = [q.pos for q in x.grupo if q.nombre == "done" and q.pos > x.pos]
            if abre and cierra and any(q.nombre in DUERME and abre[-1] <= q.pos <= cierra[0] for q in x.grupo):
                return True
        x, n = x.cont, n + 1
    return False


def sube(o, madre):
    m, k = o.madre, 0
    while m is not None and k < 30:
        if m is madre:
            return True
        m, k = m.madre, k + 1
    return False


def f3_tamano_congelado(v, va):
    """Get-Item/Get-ChildItem .Length sobre un fichero que se esta escribiendo: da la entrada de directorio, congelada."""
    mal, lecturas = [], [o for o in v if tamano(o)]
    for o in lecturas[:200]:
        if any(re.search(r"io\.file\]::open|filestream", x, I) for q in o.grupo for x in q.pal):
            continue  # ya abre el fichero: esta lectura es el respaldo
        que = pon(" ".join(o.pal[1:]), va)
        crece = PARCIAL.search(que) or en_bucle_con_espera(o) or any(
            q is not o and q.grupo is o.grupo and q.pal[1:] == o.pal[1:] and any(
                d.nombre in DUERME and min(o.pos, q.pos) < d.pos < max(o.pos, q.pos) for d in o.grupo) for q in lecturas)
        if crece:
            mal.append("(%s).Length" % o)
    return list(dict.fromkeys(mal))


PY_TROZO = re.compile(r"#[^\n]*|(?<![A-Za-z0-9_])([rRbBuUfF]{0,2})(\"\"\"|'''|\"|')")
PY_FIN = {"'": re.compile(r"(?:\\.|[^\\'\n])*'", re.S), '"': re.compile(r'(?:\\.|[^\\"\n])*"', re.S),
          "'''": re.compile(r"(?:\\.|[^\\]|\\$)*?'''", re.S), '"""': re.compile(r'(?:\\.|[^\\]|\\$)*?"""', re.S)}
RUTA_WIN = re.compile(r"(?<![A-Za-z])[A-Za-z]:\\{1,2}(?!x[0-9a-fA-F]{2})[\w.$%{]")
RUTA_UNA = re.compile(r"(?<![A-Za-z])[A-Za-z]:\\(?!\\)([^\s'\"\\]{2,})((?:\\(?!\\)[^\s'\"\\]+)*)")
PARCHEA = re.compile(r"\.replace\(|\bre\.sub\(|\.write\(|write_text\(|write_bytes\(")
COMPRUEBA = re.compile(r"\b(assert|raise)\b|SystemExit|sys\.exit\(|\bif\b[^\n]*\bin\b")
ES_PYTHON = re.compile(r"(python[\d.]*|pythonw|py)$")


def literales(codigo):
    """Literales de texto de un codigo Python: [(es_crudo, cuerpo, inicio, fin)]. Salta los comentarios."""
    v, i = [], 0
    while len(v) < 4000:
        m = PY_TROZO.search(codigo, i)
        if not m:
            break
        if m.group(2) is None:
            i = m.end()
            continue
        fin = PY_FIN[m.group(2)].match(codigo, m.end())
        if not fin:
            i = m.end()
            continue
        v.append(("r" in m.group(1).lower(), codigo[m.end():fin.end() - len(m.group(2))], m.start(), fin.end()))
        i = fin.end()
    return v


def cerca(t, a, b, lineas):
    """El trozo de t entre a y b, mas unas lineas por delante y por detras."""
    for _ in range(lineas + 1):
        a = t.rfind("\n", 0, max(a, 0))
    for _ in range(lineas + 1):
        b = t.find("\n", b + 1) if b >= 0 else b
    return t[max(a, 0):len(t) if b < 0 else b]


def codigos_python(v):
    """Codigo Python que viaja dentro de la orden: python -c, python - <<EOF, ssh ... python <<EOF, cat > x.py <<EOF."""
    for o in v:
        n, p = o.nombre, o.pal
        if ES_PYTHON.match(n):
            if "-c" in p[1:-1]:
                yield o, p[p.index("-c", 1) + 1]
            elif o.doc and (p[1:2] == ["-"] or all(x.startswith("-") for x in p[1:])):
                yield o, o.doc
            elif "-" in p[1:] and o.previa is not None and len(o.previa.pal) == 1 and o.previa.cita[0]:
                yield o, o.previa.pal[0]  # @' ... '@ | python -
        elif o.doc and n == "ssh" and re.search(r"(^|[\s\\/])python[\d.]*(\.exe)?\s+-(\s|$)", " ".join(p[1:]) + " ", I):
            yield o, o.doc
        elif o.doc and any(f.lower().endswith(".py") for _, f in o.sale):
            yield o, o.doc


def f30_ruta_en_parche(v, va):
    """Script Python que viaja (heredoc, -c, ssh) y parchea con rutas de Windows escritas con barras literales."""
    mal = []
    for o, codigo in codigos_python(v):
        codigo = codigo[:TOPE]
        if not PARCHEA.search(codigo) or not RUTA_WIN.search(codigo):
            continue
        lit = literales(codigo)
        for crudo, cuerpo, _, _ in lit:  # (a) la barra se la come Python: 'C:\base' es C:<retroceso>ase
            for m in ([] if crudo else RUTA_UNA.finditer(cuerpo)):
                if re.match(r"[abftvr0-7]", m.group(1)) or re.search(r"\\[abfnrtv0-7]", m.group(2)):
                    mal.append("literal sin r: %s" % m.group(0)[:80])
        limpio = list(codigo)  # (b) replace con ruta de Windows y ninguna comprobacion
        for _, _, a, b in lit:
            limpio[a:b] = " " * (b - a)
        limpio = "".join(limpio)
        for m in re.finditer(r"\.replace\(|\bre\.sub\(", limpio):
            k, hondo = m.end(), 1
            while k < len(limpio) and hondo and k < m.end() + 4000:
                hondo += {"(": 1, ")": -1}.get(limpio[k], 0)
                k += 1
            con_ruta = [c for _, c, a, b in lit if m.end() <= a < k and RUTA_WIN.search(c)]
            if con_ruta and not COMPRUEBA.search(cerca(limpio, m.start(), k, 3)):
                mal.append("replace sin assert: %s" % con_ruta[0][:80])
    return list(dict.fromkeys(mal))

RUTA_LIT = re.compile(r"([A-Za-z]:[\\/]|\\\\)[^*?\"<>|]*[^\\/*?\"<>|]$")
TROZO = re.compile(r"[A-Za-z0-9][\w .\\/()-]*$")


def f27_sin_separador(v, va):
    """$carpeta + 'nombre' cuando $carpeta se asigno en la misma orden sin barra final: la ruta sale pegada (ClientDatammaps)."""
    mal = []
    for o in v:
        if not o.ps:
            continue
        for i, x in enumerate(o.pal):
            if o.cita[i] or not x.startswith("$"):
                continue
            m = re.match(r"\$(\w+)\+(.+)$", x, re.S)  # ($cd+"maps") llega como una sola palabra
            if m:
                nombre, resto = m.group(1), m.group(2)
            elif re.match(r"\$\w+$", x) and o.pal[i + 1:i + 2] == ["+"] and i + 2 < len(o.pal) and o.cita[i + 2]:
                nombre, resto = x[1:], o.pal[i + 2]
            else:
                continue
            de = va.get(nombre.lower())
            base = de.pal[0] if de is not None and len(de.pal) == 1 and not de.hijas else ""
            if RUTA_LIT.match(base) and TROZO.match(resto) and not re.match(r"\d+$", resto):
                mal.append("$%s + '%s' -> %s%s" % (nombre, resto[:40], base[-40:], resto[:40]))
    return list(dict.fromkeys(mal))



CONTROLES = [
    (17, f17_bom, "Windows PowerShell guarda con BOM (o en ANSI si no pones -Encoding): JSON.parse revienta y la web se queda muerta.",
     "escribelo con python, open(ruta,'w',encoding='utf-8'), o con [IO.File]::WriteAllText('<ruta ABSOLUTA>', ($datos | Out-String), (New-Object Text.UTF8Encoding $false)). "
     "Y todo lo que LEA ese fichero con PowerShell necesita Get-Content -Raw -Encoding UTF8: sin BOM lo lee como ANSI y al guardarlo rompe las tildes. Pruebalo dos veces sobre una COPIA"),
    (20, f20_ventana, "Una tarea que apunta a un .bat abre una consola en la pantalla del usuario.",
     "apunta la tarea a pythonw.exe con el script de argumento, o a wscript.exe con un .vbs que lance el .bat oculto (Run orden, 0, False)"),
    (28, f28_por_nombre, "Por nombre cierras tambien los que comparten ejecutable (dos servidores con el mismo .exe, el Chrome del usuario) o el nombre del programa (dos agentes, cada uno con su con_turno.py).",
     "guarda el PID al lanzarlo y corta ese con taskkill /PID <pid> /T /F; o saca el PID del puerto, (Get-NetTCPConnection -LocalPort <puerto> -State Listen).OwningProcess; "
     "o filtra por Path, o por CommandLine con la ruta ENTERA del programa (el nombre solo no distingue); si es un servicio, Stop-Service"),
    (22, f22_ip_fija, "La IP la reparte el router y cambia: un timeout se puede leer como «maquina apagada».",
     "usa el nombre del equipo (ssh pc1) o una direccion que no cambie, como la de una VPN; si no tiene alias, anadelo a ~/.ssh/config con HostName <NOMBRE>"),
    (15, f15_silencio, "Silencias el error de la linea que actua y luego la das por hecha sin mirarlo.",
     "usa -ErrorAction Stop con un catch que escriba el motivo (en bash, && en vez de ;), y comprueba el resultado antes de anunciarlo"),
    (1, f1_largo_por_ssh, "OpenSSH mata lo que lanzas por ssh al cerrar la sesion: una descarga larga o un ollama create se cortan a medias.",
     "copia un script que escriba SU PROPIO log, crea la tarea con schtasks /create /tn <nombre> /tr \"<pythonw o wscript> <script>\" /sc once /st 23:59 /f, "
     "lanzala con schtasks /run /tn <nombre> y vigila el log"),
    (3, f3_tamano_congelado, "Get-Item y Get-ChildItem dan la entrada de directorio, congelada mientras el fichero se escribe: puede dar 36 MB de uno que ya va por 3,6 GB.",
     "abre el fichero: $s=[System.IO.File]::Open($ruta,'Open','Read','ReadWrite'); $s.Length; $s.Close()"),
    (30, f30_ruta_en_parche, "La barra de una ruta de Windows se pierde por el camino (C:\\base llega como C:ase) y replace no encuentra nada sin quejarse.",
     "construye la barra, B = chr(92), y concatena; pon un assert por cada reemplazo (assert viejo in s) y comprueba releyendo el fichero parcheado"),
    (27, f27_sin_separador, "La carpeta no acaba en barra y el nombre no empieza por ella: la ruta sale pegada y Test-Path dice «no existe» de algo que esta (ClientDatammaps).",
     "usa Join-Path $carpeta 'nombre'; y si la respuesta es «no hay», imprime la ruta que has mirado y lista su carpeta padre antes de afirmarlo"),
]


# ---------------------------------------------------------------- entrada y salida
def revisa(herramienta, entrada):
    """Devuelve (fila, casos, porque, remedio) del primer error sin excepcion, o None."""
    ya = {}
    es_ps = {"Bash": False, "PowerShell": True}
    if herramienta in es_ps:
        crudo = entrada.get("command") or ""
        v = todas(crudo, es_ps[herramienta])
    elif herramienta in ("Write", "Edit", "MultiEdit"):
        ruta = (entrada.get("file_path") or "").replace("\\", "/")
        crudo = "\n".join((c.get("new_string") or c.get("content") or "") for c in (entrada.get("edits") or [entrada]))
        if ruta.lower().endswith("/.ssh/config"):
            return juzga(crudo, 22, [m.strip() for m in re.findall(r"^\s*HostName[\s=]+192\.168\.\S+", crudo, I | re.M)])
        if not ruta.lower().endswith(GUION):
            return None
        antes = despues = ""
        if os.path.isfile(ruta):
            with open(ruta, encoding="utf-8-sig", errors="replace") as f:
                antes = f.read(TOPE)
        if herramienta == "Write":
            despues = crudo
        elif antes:
            despues = antes
            for c in entrada.get("edits") or [entrada]:
                despues = despues.replace(c.get("old_string") or "\0", c.get("new_string") or "", -1 if c.get("replace_all") else 1)
        v, viejas = guion(despues or crudo, ruta), guion(antes, ruta)
        ya = {fila: f(viejas, variables(viejas)) for fila, f, _, _ in CONTROLES}
    else:
        return None
    va = variables(v)
    for fila, f, _, _ in CONTROLES:
        try:
            casos = f(v, va)
        except Exception as e:  # un control roto no apaga a los demas ni para la orden
            apunta("fallo_interno", fila, "%s: %s" % (type(e).__name__, ascii(e)))
            continue
        r = juzga(crudo, fila, [x for x in casos if x not in ya.get(fila, ())])
        if r:
            return r
    return None


GUION = (".ps1", ".psm1", ".sh", ".bat", ".cmd")


def guion(t, ruta):
    """Ordenes de un fichero de guion segun su extension."""
    if ruta.lower().endswith((".ps1", ".psm1")):
        return todas(t, True)
    return todas(re.sub(r"(?im)^[ \t]*@?(rem\b|::).*$", "", t).replace("^\n", " "), False)


def juzga(crudo, fila, casos):
    """Aplica las excepciones: hace falta una con motivo por cada caso."""
    if not casos:
        return None
    motivos = [m for m in re.findall(r"permitido:%d\b[ \t]*([^\n\"'`<>]*)" % fila, crudo) if re.search(r"[^\W\d_]{3}", m)]
    if len(motivos) >= len(casos):
        apunta("excepcion", fila, casos[0], "; ".join(motivos))
        return None
    _, _, porque, remedio = next(c for c in CONTROLES if c[0] == fila)
    return fila, casos, porque, remedio


def apunta(que, fila, caso, nota=""):
    try:
        os.makedirs(os.path.dirname(REGISTRO), exist_ok=True)
        with open(REGISTRO, "a", encoding="ascii") as f:
            f.write(json.dumps({"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "que": que,
                                "fila": fila, "trozo": caso[:200], "nota": nota[:200]}) + "\n")
    except Exception:
        pass


def main():
    try:
        d = json.loads(sys.stdin.buffer.read().decode("utf-8-sig") or "{}")
        r = revisa(d.get("tool_name") or "", d.get("tool_input") or {})
        if r:
            fila, casos, porque, remedio = r
            apunta("parado", fila, casos[0], "%d casos" % len(casos))
            motivo = ("Error repetido, control %d. %s En su lugar: %s. Caso%s: %s. Si es legitimo, repite la orden con un comentario "
                      "permitido:%d y el motivo detras%s." % (fila, porque, remedio, "s" if len(casos) > 1 else "",
                                                              " // ".join(c[:160] for c in casos[:3]), fila, ", uno por caso" if len(casos) > 1 else ""))
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                     "permissionDecisionReason": motivo}}))
    except Exception as e:
        apunta("fallo_interno", 0, "%s: %s" % (type(e).__name__, ascii(e)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
