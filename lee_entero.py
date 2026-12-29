# -*- coding: utf-8 -*-
"""lee_entero.py - hook PreToolUse: no se edita un fichero de codigo sin haberlo
leido entero, y no se edita si otro lo ha tocado desde que se leyo.

El problema que ataca: un agente escribe una pieza, otro entra a añadir algo sin
leerla entera, lo añade en otra parte con otro nombre, y las dos cosas pelean. Ese
fallo solo lo encuentra quien lee el codigo completo.

Lo que hace:

  1) COMPROBADO, no prometido. El hook lee el transcript de la sesion y mira las
     llamadas Read de verdad. Un Read con offset/limit cuenta solo el tramo que
     cubre; los tramos se suman y tienen que cubrir el fichero entero.

  2) LECTURA CADUCADA. Si el fichero cambio en disco DESPUES de la ultima lectura
     (otro agente, otra sesion, una persona), lo leido ya no describe lo que hay.
     Se deniega y a releer.

  3) LAS ESCRITURAS PROPIAS NO CADUCAN. apunta_escritura.py (PostToolUse) guarda el
     sha256 del fichero despues de cada escritura de esta sesion. Si el disco sigue
     teniendo ese sha256, nadie ha entrado detras y la lectura sigue valiendo. Se
     compara el CONTENIDO, no la hora: una ventana de tiempo se cuela si otro
     proceso escribe justo despues.

  4) VECINDAD. En un fichero grande no hace falta leerlo entero para un Edit: basta
     con la zona que se toca y quien la usa, calculada por vecindad.py (el nodo del
     AST que contiene la edicion y sus llamadores). Si no se puede calcular, se
     exige el 100 %.

Ambito: ficheros de codigo (y markdown) bajo las raices. Las raices salen de
LEE_ENTERO_RAICES (rutas separadas por os.pathsep) o, si no esta, de la carpeta
del proyecto (CLAUDE_PROJECT_DIR, o el cwd del evento). Fuera de las raices el hook
no actua.

Lo que este hook NO resuelve: que lo mismo se añada en OTRO fichero con otro
nombre. Leer entero el fichero que se edita no dice que eso ya exista en otro sitio.

Pruebas: prueba_lee_entero.py, prueba_subagentes.py y apunta_escritura.py --prueba.
"""

import hashlib
import io
import json
import os
import sys

# `vecindad.py` y `rutas.py` viven aqui al lado. El hook lo lanza el harness desde
# cualquier cwd, asi que la carpeta se pone a mano, y NO se hace `cd` a ella: un
# `sys.path[0]` heredado del directorio de trabajo es el vector del module shadowing.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rutas  # noqa: E402

# La salida de un hook la lee Claude Code como UTF-8. En Windows, print()
# usa cp1252 por defecto y falla con un guion largo o unas comillas
# angulares: el hook termina con error y su decision se pierde en silencio.
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

CODIGO = (".py", ".js", ".ts", ".jsx", ".tsx", ".ps1", ".psm1", ".vbs", ".bat",
          ".cmd", ".html", ".css", ".cs", ".java", ".go", ".rs", ".sh",
          # El markdown entra porque hay .md que DECIDEN algo: instrucciones del
          # agente, indices, reglas. Editarlos a ciegas tiene el mismo riesgo que
          # el codigo. Entra con vecindad por seccion, ver vecindad.py.
          ".md", ".markdown")
# Fuera lo que no es codigo propio: pesa y no aporta. Se compara con "/" como
# separador, venga la ruta como venga.
FUERA = ("/node_modules/", "/.git/", "/dist/", "/build/", "/site-packages/",
         "/venv/", "/.venv/", "/__pycache__/")
ESCRIBEN = ("Edit", "MultiEdit", "Write")


def responde(decision, motivo):
    """La respuesta del hook al harness: `allow` o `deny`, con su motivo.

    `ask` NO frena nada con `bypassPermissions` puesto: el harness concede el
    permiso solo y el dialogo no llega a salir. Solo `deny` para de verdad.
    """
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": decision,
        "permissionDecisionReason": motivo}}, ensure_ascii=False))
    sys.exit(0)


def raices(evento=None):
    """Las carpetas bajo las que actua el freno, normalizadas.

    LEE_ENTERO_RAICES manda si esta puesta. Si no, la carpeta del proyecto. Si no
    hay ninguna de las dos, la lista sale vacia y el hook no actua.
    """
    fuera = rutas.lista("LEE_ENTERO_RAICES") or [rutas.proyecto(evento)]
    return [os.path.normcase(os.path.abspath(r)) for r in fuera if r]


def es_codigo(ruta, donde=None):
    """Si ese fichero entra bajo el freno de lectura: bajo una raiz y de codigo."""
    r = os.path.normcase(os.path.abspath(ruta))
    if donde is None:
        donde = raices()
    if not any(r == d or r.startswith(d.rstrip("\\/") + os.sep) for d in donde):
        return False
    if not r.endswith(CODIGO):
        return False
    plano = r.replace("\\", "/")
    return not any(x in plano for x in FUERA)


# --- La huella de las escrituras propias -------------------------------------
# La escribe apunta_escritura.py (PostToolUse) y la lee este hook. Un fichero por
# ruta tocada, no uno global: dos escrituras a la vez no se pisan porque no
# comparten fichero.
REGISTRO = rutas.estado("escrituras")
# Por encima de esto no se calcula el sha. Un fichero de codigo de 16 MB es raro, y
# si lo hay, es mejor releerlo que tener el hook leyendo bytes.
TOPE_HASH = 16 * 1024 * 1024


def fichero_registro(ruta):
    """El registro de esa ruta. El nombre es un hash: no compone rutas."""
    clave = hashlib.sha1(
        os.path.normcase(os.path.abspath(ruta)).encode("utf-8")).hexdigest()[:16]
    return os.path.join(REGISTRO, clave + ".json")


def sha_de(ruta):
    """sha256 del fichero, o None si no se puede. Unos milisegundos por fichero."""
    try:
        if os.path.getsize(ruta) > TOPE_HASH:
            return None
        h = hashlib.sha256()
        with io.open(ruta, "rb") as f:
            for trozo in iter(lambda: f.read(65536), b""):
                h.update(trozo)
        return h.hexdigest()
    except Exception:
        return None


def mia(ruta, sesion):
    """La ultima escritura propia sobre este fichero, SI el disco sigue tal cual quedo.

    Devuelve None, y entonces el hook decide como si no hubiera registro, cuando no
    hay registro, cuando el registro es de otra sesion, o cuando el contenido en
    disco ya no es el que se escribio. Ese ultimo caso es el que importa: significa
    que ha entrado otro, y ahi el freno tiene que seguir frenando.
    """
    if not sesion:
        return None
    try:
        with io.open(fichero_registro(ruta), encoding="utf-8") as f:
            reg = json.load(f)
    except Exception:
        return None
    if reg.get("sesion") != sesion:
        return None
    # El nombre del registro es un hash de la ruta, asi que se comprueba la ruta
    # que lleva dentro por si dos rutas cayeran en el mismo fichero. Un nombre
    # compuesto con un hash puede colisionar sin que salte nada.
    if os.path.normcase(str(reg.get("ruta", ""))) != os.path.normcase(ruta):
        return None
    if not reg.get("sha") or sha_de(ruta) != reg["sha"]:
        return None
    return reg


# Por debajo de esto, un Read sin offset/limit cabe entero y se puede dar por bueno.
# Por encima, el lector TRUNCA a ~25.000 tokens y devuelve solo las primeras lineas,
# asi que "sin offset" ya no significa "lo he visto todo".
CABE_ENTERO = 50 * 1024
# Lo que garantiza devolver una lectura truncada. Un fichero de 63 KB se corto en la
# linea 1.048 de 1.380; se tira por lo bajo a proposito: es un suelo, no una estimacion.
SUELO_TRUNCADO = 900


def quien(d):
    """Quien hace esta escritura: la sesion o, dentro de ella, el subagente.

    El harness pone `agent_id` en el evento solo cuando la llamada sale de un subagente.
    El `session_id` es el mismo para el padre y para todos los suyos, asi que solo no
    distingue: lo que escribia un subagente contaria como escrito por el padre.
    """
    sesion, agente = d.get("session_id") or "", d.get("agent_id") or ""
    return "%s/%s" % (sesion, agente) if sesion and agente else sesion


def transcripts_de(transcript, agente=""):
    """El transcript de QUIEN EDITA, y solo el suyo.

    A un subagente el harness le pasa el transcript del PADRE, y sus llamadas Read no
    estan ahi: se escriben en `<sesion>/subagents/agent-<id>.jsonl`.

    Cada uno responde de lo que ha leido el. Si se juntaran todos, lo que lee un
    subagente autorizaria al padre, que no lo ha visto; y si solo se mirara el padre,
    un subagente que acaba de leer el fichero no podria editarlo.

    Si el transcript del subagente no aparece, no se le puede juzgar solo y se miran
    todos.
    """
    if not agente:
        return [transcript]
    suyo = "agent-%s.jsonl" % agente
    todos = []
    try:
        for base, _, nombres in os.walk(
                os.path.join(os.path.splitext(transcript)[0], "subagents")):
            if suyo in nombres:
                return [os.path.join(base, suyo)]
            todos += [os.path.join(base, n) for n in sorted(nombres)
                      if n.endswith(".jsonl")]
    except Exception:
        pass
    return [transcript] + todos


def lecturas(transcript, ruta, agente=""):
    """Saca del transcript los TRAMOS leidos de este fichero: (ini, fin, momento).

    No basta con un booleano de "lo leyo entero". Un Read sin parametros sobre un
    fichero grande lo corta el lector, asi que no cuenta como entero; y un Read por
    paginas que cubre el 100 % si cuenta. Por eso se acumulan tramos y se exige que
    cubran el fichero de la primera linea a la ultima.

    Se filtra por texto antes de parsear cada linea porque el transcript puede pasar
    de varios MB y en un hook eso se nota.
    """
    base = os.path.basename(ruta)
    obj = os.path.normcase(ruta)
    grande = os.path.getsize(ruta) > CABE_ENTERO
    fuera = []
    for n, t in enumerate(transcripts_de(transcript, agente)):
        try:
            with io.open(t, encoding="utf-8", errors="ignore") as f:
                for linea in f:
                    if base not in linea or '"Read"' not in linea:
                        continue
                    try:
                        d = json.loads(linea)
                    except Exception:
                        continue
                    m = d.get("message") or {}
                    cont = m.get("content")
                    if not isinstance(cont, list):
                        continue
                    for c in cont:
                        if not isinstance(c, dict) or c.get("type") != "tool_use":
                            continue
                        if c.get("name") != "Read":
                            continue
                        inp = c.get("input") or {}
                        if os.path.normcase(str(inp.get("file_path", ""))) != obj:
                            continue
                        if "offset" in inp or "limit" in inp:
                            ini = int(inp.get("offset") or 1)
                            lim = int(inp.get("limit") or 10 ** 9)
                            fin = ini + lim - 1
                        else:
                            # sin parametros: entero si cabe, y si no, solo lo que
                            # el lector garantiza antes de cortar
                            ini, fin = 1, (10 ** 9 if not grande else SUELO_TRUNCADO)
                        fuera.append((ini, fin, d.get("timestamp", "")))
        except Exception:
            if n == 0:
                return None               # sin el principal no se puede juzgar
            continue                      # un transcript de subagente ilegible: sigo
    return fuera


def calcula_vecindad(ruta, herramienta, inp):
    """(tramos, motivo) para este fichero y esta edicion. `tramos` None = no hay.

    Los dos guards viven AQUI y en un solo sitio, para que no se pueda pedir vecindad
    por un camino y no por otro:

      - Solo por encima de CABE_ENTERO. Por debajo, leer el fichero entero cuesta poco
        y protege mas. Relajar ahi no ahorra y abre hueco.
      - Solo en Edit y MultiEdit. Un Write pisa el fichero entero, asi que no hay
        "zona que tocas" que valga.

    Un fallo aqui devuelve (None, ...) y el hook sigue exigiendo el 100 %: la
    relajacion nunca puede venir de un error.
    """
    if herramienta not in ("Edit", "MultiEdit"):
        return None, u"un %s pisa mas que una zona" % (herramienta or "?")
    try:
        if os.path.getsize(ruta) <= CABE_ENTERO:
            return None, u"cabe entero, y leerlo entero es mas seguro"
        import vecindad as V
        with io.open(ruta, encoding="utf-8", errors="replace") as f:
            texto = f.read()
        return V.calcula(ruta, texto, agujas_de(inp))
    except Exception:
        return None, u""


def pide_la_vecindad(ruta, vecindad, motivo, extra):
    """El mensaje que convierte el freno en un indice: que leer, no «leelo entero»."""
    import vecindad as V
    try:
        with io.open(ruta, encoding="utf-8", errors="ignore") as f:
            total = sum(1 for _ in f)
    except OSError:
        total = 0
    return (u"%s tiene %d lineas. No hace falta entero: editas dentro de una zona "
            u"conocida (%s).%s Lee esto y repite:\n%s"
            % (os.path.basename(ruta), total, motivo, extra,
               V.como_leerlo(ruta, vecindad)))


def agujas_de(inp):
    """Los `old_string` de la edicion: uno en Edit, varios en MultiEdit.

    En Write no hay ninguno y eso es correcto: Write pisa el fichero entero, asi que
    la vecindad no aplica y se sigue exigiendo todo.
    """
    fuera = []
    if isinstance(inp.get("old_string"), str) and inp["old_string"]:
        fuera.append(inp["old_string"])
    for e in (inp.get("edits") or []):
        if isinstance(e, dict) and isinstance(e.get("old_string"), str) and e["old_string"]:
            fuera.append(e["old_string"])
    return fuera


def momento(ts):
    """El timestamp ISO del transcript en segundos. Sin fecha -> 0 (no vale)."""
    try:
        import datetime
        return datetime.datetime.fromisoformat(
            str(ts).replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0


def sin_cubrir(tramos, total, desde=1):
    """Primer hueco que queda sin leer entre `desde` y `total`, o None si no hay."""
    borde = desde
    for ini, fin in sorted((min(a, b), max(a, b)) for a, b, *_ in tramos):
        if fin < desde:
            continue
        if ini > borde:
            return (borde, min(ini - 1, total))
        borde = max(borde, fin + 1)
        if borde > total:
            return None
    return None if borde > total else (borde, total)


def cubre_la_vecindad(vigentes, vecindad):
    """True si lo leido cubre TODOS los tramos que la vecindad pide.

    La vecindad releva a la cobertura del 100 %, asi que aqui no vale aproximar: cada
    tramo se comprueba entero. Si falta un trozo de uno solo, no cubre.
    """
    for a, b, _ in vecindad:
        if sin_cubrir(vigentes, b, a) is not None:
            return False
    return True


def lee_evento():
    """El evento del harness, decodificado como UTF-8 SIEMPRE.

    En Windows `sys.stdin` decodifica con la codificacion de la consola (cp1252), no
    con la del que escribe. Leido como texto, un `old_string` con una tilde llega
    roto: `día` entra como `dÃ­a`, un caracter mas. La cadena rota no aparece en el
    fichero, la vecindad devuelve «tu old_string no aparece» y el freno pide el
    fichero ENTERO. No da error: solo acierta menos.

    `prueba_entrada_utf8.py` recorre la carpeta y falla si un hook vuelve a leer
    stdin como texto.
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
        return
    if d.get("tool_name") not in ESCRIBEN:
        return
    inp = d.get("tool_input") or {}
    ruta = inp.get("file_path", "")
    if not ruta or not es_codigo(ruta, raices(d)):
        return
    if not os.path.exists(ruta):
        return                            # fichero nuevo: no hay nada que leer

    lec = lecturas(d.get("transcript_path", ""), ruta, d.get("agent_id") or "")
    if lec is None:
        return                            # no se ha podido mirar: no estorbo
    nombre = os.path.basename(ruta)

    # Lo que esta sesion escribio, si el disco sigue tal cual quedo. Un Write es
    # conocimiento del fichero ENTERO: lo escribio entero. Un Edit no añade
    # cobertura, pero mantiene vigente lo que ya se habia leido.
    huella = mia(ruta, quien(d))
    # `entero` es pegajoso: un Write en esta sesion sigue contando aunque despues
    # haya Edits. Se mira tambien `herramienta` para registros sin ese campo.
    escrito_entero = bool(huella) and (huella.get("herramienta") == "Write"
                                       or bool(huella.get("entero")))

    # La vecindad se calcula ANTES de denegar, no despues: en el caso mas comun
    # (no haber abierto el fichero aun) el mensaje tiene que decir que leer, no
    # «leelo entero».
    vecindad, motivo = calcula_vecindad(ruta, d.get("tool_name"), inp)

    if not lec and not escrito_entero:
        if vecindad:
            responde("deny", pide_la_vecindad(ruta, vecindad, motivo, u""))
        responde("deny",
                 u"%s ya existe y no lo has leido en esta sesion. Leelo entero "
                 u"antes de tocarlo: si otro agente metio ahi algo, editar a "
                 u"ciegas es como se crean dos cambios que se pisan sin verse.%s"
                 % (nombre, (u" (Vecindad no: %s.)" % motivo) if motivo else u""))

    try:
        with io.open(ruta, encoding="utf-8", errors="ignore") as f:
            total = sum(1 for _ in f)
    except OSError:
        return
    total = max(total, 1)

    # Lectura caducada: lo leido ANTES del ultimo cambio en disco ya no describe el
    # fichero, asi que no cuenta como cobertura. Se descarta ANTES de medir para
    # cubrir el caso mixto: leo la primera mitad, alguien toca el fichero, leo la
    # segunda. Sumadas cubren el 100 % y son de dos ficheros distintos.
    #
    # Salvo que el ultimo cambio sea propio: si el sha256 del disco es el que dejo
    # la ultima escritura de esta sesion, nadie ha entrado detras y lo leido sigue
    # describiendo el fichero. En cuanto el sha NO casa, mia() devuelve None.
    cambio = 0.0 if huella else os.path.getmtime(ruta)
    vigentes = [t for t in lec if momento(t[2]) > cambio - 1]
    caducadas = len(lec) - len(vigentes)
    if escrito_entero:
        vigentes.append((1, total, ""))
    elif huella and int(huella.get("crecio") or 0) > 0:
        # Lo que el fichero ha crecido por ediciones propias lo escribio esta
        # sesion linea a linea, asi que cuenta como visto. Sin esto, un Edit que
        # mete lineas en un fichero grande manda a releer justo lo que se acaba de
        # escribir. Se perdona la cola EXACTA que midio
        # apunta_escritura.crecimiento(), no el resto.
        crecio = int(huella["crecio"])
        vigentes.append((max(total - crecio + 1, 1), total, ""))

    hueco = sin_cubrir(vigentes, total)
    if not hueco:
        return

    # Lo que releva a la cobertura del 100 % no es una cabecera escrita a mano: eso
    # depende de que alguien la escriba bien. Es la vecindad CALCULADA: el nodo del
    # AST que contiene la edicion mas quien lo llama. Se calcula arriba, con sus
    # guards, y en un solo sitio.
    if vecindad and cubre_la_vecindad(vigentes, vecindad):
        return                            # has visto lo que tocas y quien lo usa

    a, b = hueco
    extra = (u" %d lectura(s) tuyas ya no valen: el fichero cambio en disco "
             u"despues de hacerlas." % caducadas) if caducadas else u""
    if vecindad:
        responde("deny", pide_la_vecindad(ruta, vecindad, motivo, extra))
    responde("deny",
             u"%s tiene %d lineas y te falta ver de la %d a la %d.%s Leelas "
             u"-Read con offset=%d- y podras editarlo: vale por paginas seguidas, "
             u"lo que no vale es tocarlo sin haber visto un tramo.%s"
             % (nombre, total, a, b, extra, a,
                (u" (Vecindad no: %s.)" % motivo) if motivo else u""))


if __name__ == "__main__":
    main()
