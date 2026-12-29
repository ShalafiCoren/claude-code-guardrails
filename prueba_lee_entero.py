# -*- coding: utf-8 -*-
"""Banco de pruebas de lee_entero.py. Se ejecuta y dice si el hook decide bien.

Por que existe: un hook que decide mal no avisa, solo permite o deniega. Un caso
concreto: dar por "leido entero" un Read que el lector ha truncado, y rechazar una
lectura por paginas que si cubre el 100 %. Las dos cosas a la vez dejan pasar lo
inseguro y bloquean lo correcto, sin un solo error.

De ahi la regla: si el hook cambia, esto se pasa. Cada caso monta un fichero de prueba
y un transcript falso con las lecturas que se quieren simular, y comprueba la decision.
Todo va en una carpeta temporal que se borra al acabar.

    python -I prueba_lee_entero.py
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

sys.stdout.reconfigure(encoding="utf-8")
# El de al lado, para poder probar una copia antes de instalarla.
HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lee_entero.py")
# Una carpeta temporal propia, que es a la vez la raiz del freno y el estado del hook.
# Se fija en el entorno ANTES de lanzar el hook y de importar apunta_escritura.
BANCO = tempfile.mkdtemp(prefix="prueba_lee_entero_")
os.environ["GUARDRAILS_ESTADO"] = os.path.join(BANCO, "_estado")
os.environ["LEE_ENTERO_RAICES"] = BANCO


def escribe_codigo(nombre, lineas):
    ruta = os.path.join(BANCO, nombre)
    io.open(ruta, "w", encoding="utf-8").write(
        "".join("# linea %d de relleno para dar cuerpo al fichero\n" % i
                for i in range(1, lineas + 1)))
    return ruta


def escribe_transcript(nombre, ruta_leida, lecturas, cuando=None):
    """lecturas: lista de None (Read entero) o (offset, limit)."""
    tp = os.path.join(BANCO, nombre)
    ts = cuando or (time.time() + 5)      # por defecto, POSTERIOR al fichero
    with io.open(tp, "w", encoding="utf-8") as f:
        for k, lec in enumerate(lecturas):
            inp = {"file_path": ruta_leida}
            if lec:
                inp["offset"], inp["limit"] = lec
            f.write(json.dumps({
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z",
                                           time.gmtime(ts + k)),
                "message": {"content": [{"type": "tool_use", "name": "Read",
                                         "input": inp}]}}) + "\n")
    return tp


def decide(ruta, transcript, herramienta="Edit", sesion="", agente=""):
    """Lo que responde el hook: 'deny', 'ask', o 'pasa' si no dice nada.

    `agente` es el subagente que edita. Vacio, el hilo principal: ahi el harness no
    manda `agent_id`.
    """
    ev = {"tool_name": herramienta, "tool_input": {"file_path": ruta},
          "transcript_path": transcript, "session_id": sesion}
    if agente:
        ev["agent_id"] = agente
    ent = json.dumps(ev)
    p = subprocess.run([sys.executable, "-I", HOOK], input=ent.encode("utf-8"),
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    salida = p.stdout.decode("utf-8", "ignore").strip()
    if not salida:
        return "pasa", ""
    try:
        d = json.loads(salida)["hookSpecificOutput"]
        return d["permissionDecision"], d["permissionDecisionReason"]
    except Exception:
        return "ROTO", salida + p.stderr.decode("utf-8", "ignore")[:200]


# Un fichero de 1.600 lineas pasa de 50 KB: para el hook es "grande" y un Read sin
# parametros no le cabe. Uno de 120 lineas cabe de sobra.
GRANDE = escribe_codigo("grande.py", 1600)
PEQUE = escribe_codigo("peque.py", 120)
DATOS = escribe_codigo("datos.json", 300)      # .json: el hook no debe meterse

CASOS = [
    # (que se prueba, ruta, lecturas simuladas, decision esperada)
    (u"pequeno leido entero -> pasa", PEQUE, [None], "pasa"),
    (u"sin haberlo leido -> deny", PEQUE, [], "deny"),
    (u"GRANDE con Read sin params (truncado) -> deny",
     GRANDE, [None], "deny"),
    (u"GRANDE por paginas que cubren -> pasa",
     GRANDE, [(1, 800), (801, 900)], "pasa"),
    (u"GRANDE por paginas con hueco -> deny", GRANDE, [(1, 400), (900, 800)], "deny"),
    (u"GRANDE cubierto pero al reves -> pasa", GRANDE, [(801, 900), (1, 800)], "pasa"),
    (u".json: no es codigo -> pasa", DATOS, [], "pasa"),
    (u"Read en vez de Edit -> pasa", GRANDE, [], "pasa"),
]

fallos = 0
for i, (que, ruta, lecs, esp) in enumerate(CASOS):
    tp = escribe_transcript("t%d.jsonl" % i, ruta, lecs)
    hta = "Read" if "Read en vez" in que else "Edit"
    got, motivo = decide(ruta, tp, hta)
    bien = got == esp
    fallos += 0 if bien else 1
    print(u"[%s] %-58s esperado=%-5s salio=%s" % ("OK" if bien else "MAL", que, esp, got))
    if not bien and motivo:
        print(u"        motivo: %s" % motivo[:150])

# Caducidad: leido ANTES de que el fichero cambiara.
tp = escribe_transcript("t_caduca.jsonl", PEQUE, [None],
                        cuando=os.path.getmtime(PEQUE) - 600)
got, motivo = decide(PEQUE, tp)
bien = got == "deny"
fallos += 0 if bien else 1
print(u"[%s] %-58s esperado=deny  salio=%s"
      % ("OK" if bien else "MAL", u"lectura anterior al cambio en disco -> deny", got))

# Caso mixto, el que se colaba: media leida antes del cambio, media despues.
tp = os.path.join(BANCO, "t_mixto.jsonl")
viejo = os.path.getmtime(GRANDE) - 600
with io.open(tp, "w", encoding="utf-8") as f:
    for ts, (off, lim) in ((viejo, (1, 800)), (time.time() + 5, (801, 900))):
        f.write(json.dumps({
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(ts)),
            "message": {"content": [{"type": "tool_use", "name": "Read",
                                     "input": {"file_path": GRANDE, "offset": off,
                                               "limit": lim}}]}}) + "\n")
got, motivo = decide(GRANDE, tp)
bien = got == "deny"
fallos += 0 if bien else 1
print(u"[%s] %-58s esperado=deny  salio=%s"
      % ("OK" if bien else "MAL", u"mitad leida antes del cambio, mitad despues -> deny", got))

# --- Un cambio PROPIO no invalida la lectura propia -----------------------------
# Lo de arriba prueba el freno; esto prueba lo que NO debe frenar. Van juntos a
# proposito: medir solo que ya no molesta no dice si sigue protegiendo. El caso 5
# es el control positivo (que entre otro y ENTONCES si deniegue), y sin el, esta
# tanda daria verde con el freno desarmado.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from apunta_escritura import apunta, olvida  # noqa: E402
from lee_entero import quien  # noqa: E402

SES = "sesion-de-prueba-1234"


def caso(que, esperado, ruta, transcript, sesion=SES, agente=""):
    global fallos
    got, motivo = decide(ruta, transcript, "Edit", sesion, agente)
    bien = got == esperado
    fallos += 0 if bien else 1
    print(u"[%s] %-58s esperado=%-5s salio=%s"
          % ("OK" if bien else "MAL", que, esperado, got))
    if not bien and motivo:
        print(u"        motivo: %s" % motivo[:150])


# 1. Leo entero, edito yo -el fichero cambia en disco-, vuelvo a editar.
MIO = escribe_codigo("mio.py", 100)
t_mio = escribe_transcript("t_mio.jsonl", MIO, [None],
                           cuando=os.path.getmtime(MIO) - 60)
time.sleep(0.02)
io.open(MIO, "a", encoding="utf-8").write("# lo escribo yo\n")
apunta(MIO, "Edit", SES)
caso(u"leido entero + Edit propio detras -> pasa", "pasa", MIO, t_mio)

# 2. Lo mismo sin el apunte: tiene que seguir denegando.
SINAP = escribe_codigo("sinapunte.py", 100)
t_sin = escribe_transcript("t_sin.jsonl", SINAP, [None],
                           cuando=os.path.getmtime(SINAP) - 60)
time.sleep(0.02)
io.open(SINAP, "a", encoding="utf-8").write("# cambio sin apuntar\n")
caso(u"cambio en disco SIN apunte -> deny", "deny", SINAP, t_sin)

# 3. Fichero que cree yo con Write y no he leido nunca.
NUEVO = escribe_codigo("nuevo.py", 40)
t_vacio = escribe_transcript("t_vacio.jsonl", NUEVO, [])
apunta(NUEVO, "Write", SES)
caso(u"lo cree yo con Write, sin ningun Read -> pasa", "pasa", NUEVO, t_vacio)

# 4. Un Write mio da el fichero entero aunque no quepa en un Read.
NUEVOG = escribe_codigo("nuevogrande.py", 1600)
t_vacio2 = escribe_transcript("t_vacio2.jsonl", NUEVOG, [])
apunta(NUEVOG, "Write", SES)
caso(u"Write mio sobre fichero GRANDE, sin Reads -> pasa", "pasa", NUEVOG, t_vacio2)

# 5. CONTROL POSITIVO. Igual que el caso 1, pero entra OTRO detras de mi Edit.
#    Si esto pasara, el freno habria dejado de frenar sin decirlo.
time.sleep(0.02)
io.open(MIO, "a", encoding="utf-8").write("# esto lo escribe OTRO\n")
caso(u"CONTROL: otro escribe detras de mi Edit -> deny", "deny", MIO, t_mio)

# 6. El apunte es de otra sesion: no vale, aunque el contenido case.
apunta(MIO, "Edit", "otra-sesion-distinta")
caso(u"apunte de OTRA sesion -> deny", "deny", MIO, t_mio)

# 7. El arreglo no regala cobertura: un Edit mio sobre un fichero medio leido
#    sigue faltando lo que falta.
MEDIO = escribe_codigo("medio.py", 1600)
t_medio = escribe_transcript("t_medio.jsonl", MEDIO, [(1, 400)],
                             cuando=os.path.getmtime(MEDIO) - 60)
time.sleep(0.02)
io.open(MEDIO, "a", encoding="utf-8").write("# lo escribo yo\n")
apunta(MEDIO, "Edit", SES)
caso(u"Edit mio pero solo lei 400 de 1600 -> deny", "deny", MEDIO, t_medio)

# 8, 9 y 10. Mi Edit hace CRECER un fichero grande. Las lineas nuevas las escribi
#    yo, asi que cuentan como vistas -- pero solo las que el apunte midio. Sin esto
#    el hook manda a releer lo que uno acaba de escribir, y con esto de mas dejaria
#    editar lo que nadie ha visto.
def crece(nombre, apuntado):
    """Fichero de 1.600 lineas leido justo hasta el final; le meto 50 lineas.

    El `olvida` no es adorno: el crecimiento se acumula por sesion y esta usa una
    FIJA, asi que sin borrar el registro cada corrida heredaria el acumulado de la
    anterior, y el caso de «solo 10 son mias» cambiaria de deny a pasa a la quinta
    corrida. Una prueba que se pasa una sola vez no dice si arrastra estado.
    """
    r = escribe_codigo(nombre + ".py", 1600)
    olvida(r)
    t = escribe_transcript("t_" + nombre + ".jsonl", r, [(1, 1600)],
                           cuando=os.path.getmtime(r) - 60)
    time.sleep(0.02)
    io.open(r, "a", encoding="utf-8").write("# linea que meto yo\n" * 50)
    apunta(r, "Edit", SES, apuntado)
    return r, t

r, t = crece("crece", 50)
caso(u"mi Edit mete 50 lineas y las 50 estan apuntadas -> pasa", "pasa", r, t)
r, t = crece("crece0", 0)
caso(u"las mismas 50 sin apuntar el crecimiento -> deny", "deny", r, t)
r, t = crece("crece10", 10)
caso(u"crecio 50 y solo 10 son mias -> deny (no perdona de mas)", "deny", r, t)

# --- La vecindad calculada ---------------------------------------------------
# Releva a la cobertura del 100 % en ficheros que no caben en un Read. Lo que se
# prueba aqui no es que vecindad.py acierte -eso lo prueba su propio banco- sino que
# el hook la USA bien: que pase cuando se ha leido la zona, que siga denegando cuando
# no, y sobre todo que NO se relaje donde no toca.
def decide_edit(ruta, transcript, old, sesion=SES, herramienta="Edit"):
    ent = json.dumps({"tool_name": herramienta,
                      "tool_input": {"file_path": ruta, "old_string": old},
                      "transcript_path": transcript, "session_id": sesion})
    p = subprocess.run([sys.executable, "-I", HOOK], input=ent.encode("utf-8"),
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    s = p.stdout.decode("utf-8", "ignore").strip()
    if not s:
        return "pasa", ""
    try:
        d = json.loads(s)["hookSpecificOutput"]
        return d["permissionDecision"], d["permissionDecisionReason"]
    except Exception:
        return "ROTO", s[:200]


def caso_v(que, esperado, ruta, transcript, old, herramienta="Edit"):
    global fallos
    got, motivo = decide_edit(ruta, transcript, old, herramienta=herramienta)
    bien = got == esperado
    fallos += 0 if bien else 1
    print(u"[%s] %-58s esperado=%-5s salio=%s"
          % ("OK" if bien else "MAL", que, esperado, got))
    if not bien and motivo:
        print(u"        motivo: %s" % motivo[:200])


# Un .py grande de verdad, con una funcion larga en medio y quien la llama al final.
VECI = os.path.join(BANCO, "veci.py")
cuerpo = ["# cabecera del fichero de prueba, con relleno para pasar de los 50 KB\n"]
cuerpo += ["# relleno %d %s\n" % (i, "x" * 60) for i in range(1, 900)]
INI_FUN = len(cuerpo) + 1
cuerpo += ["def diana(a):\n"]
cuerpo += ["    b%d = %d  # %s\n" % (i, i, "y" * 50) for i in range(1, 60)]
cuerpo += ["    return AGUJA_UNICA\n"]
FIN_FUN = len(cuerpo)
cuerpo += ["# relleno %d %s\n" % (i, "z" * 60) for i in range(1, 900)]
cuerpo += ["def usa():\n", "    return diana(1)\n"]
LLAMADOR = len(cuerpo)
io.open(VECI, "w", encoding="utf-8", newline="\n").write("".join(cuerpo))
TOTAL_V = len(cuerpo)

# 1. Leo SOLO la funcion y su llamador -> pasa, aunque falte el 90 % del fichero.
t_v = escribe_transcript("t_veci.jsonl", VECI,
                         [(INI_FUN - 8, FIN_FUN - INI_FUN + 12),
                          (LLAMADOR - 4, 8)])
caso_v(u"vecindad: lei la funcion y su llamador -> pasa", "pasa",
       VECI, t_v, "    return AGUJA_UNICA\n")

# 2. CONTROL POSITIVO: leo la funcion pero NO al llamador -> deny. Sin este caso, la
#    relajacion podria estar aceptando cualquier trozo y no se veria.
t_v2 = escribe_transcript("t_veci2.jsonl", VECI,
                          [(INI_FUN - 8, FIN_FUN - INI_FUN + 12)])
caso_v(u"vecindad: sin leer al llamador -> deny", "deny",
       VECI, t_v2, "    return AGUJA_UNICA\n")

# 3. CONTROL POSITIVO: leo un trozo cualquiera lejos de la edicion -> deny.
t_v3 = escribe_transcript("t_veci3.jsonl", VECI, [(1, 200)])
caso_v(u"vecindad: leido un trozo que no es -> deny", "deny",
       VECI, t_v3, "    return AGUJA_UNICA\n")

# 4. Un old_string que no existe: no hay vecindad, se exige el fichero entero.
caso_v(u"vecindad: old_string inexistente -> deny (y lo dice)", "deny",
       VECI, t_v, "esto no esta en el fichero")

# 5. Write no lleva old_string: la vecindad no aplica y sigue el 100 %.
caso_v(u"vecindad: un Write no se relaja -> deny", "deny",
       VECI, t_v, "", herramienta="Write")

# 6. Fichero PEQUENO: aunque haya vecindad, se lee entero. Es mas barato y mas seguro.
PQ = os.path.join(BANCO, "veci_peque.py")
io.open(PQ, "w", encoding="utf-8", newline="\n").write(
    "def chica():\n    return AGUJA2\n" + "# relleno\n" * 100)
t_pq = escribe_transcript("t_veci_pq.jsonl", PQ, [(1, 2)])
caso_v(u"vecindad: en un fichero pequeno no se relaja -> deny", "deny",
       PQ, t_pq, "    return AGUJA2\n")

# 7. Markdown, que tambien entra en el freno: leo su seccion -> pasa.
MD = os.path.join(BANCO, "veci.md")
lin = ["# Titulo del documento\n", "intro\n"]
lin += ["texto de relleno %d %s\n" % (i, "w" * 60) for i in range(1, 900)]
lin += ["\n## La seccion buena\n"]
INI_SEC = len(lin)
lin += ["contenido %d\n" % i for i in range(1, 40)]
lin += ["AGUJA_MD\n"]
FIN_SEC = len(lin)
lin += ["\n## Otra seccion\n"] + ["mas relleno %s\n" % ("v" * 60) for _ in range(900)]
io.open(MD, "w", encoding="utf-8", newline="\n").write("".join(lin))
t_md = escribe_transcript("t_veci_md.jsonl", MD,
                          [(1, 6), (INI_SEC, FIN_SEC - INI_SEC + 3)])
caso_v(u"markdown: lei la cabecera y su seccion -> pasa", "pasa",
       MD, t_md, "AGUJA_MD\n")

# 8. CONTROL POSITIVO del markdown: sin la cabecera no basta.
t_md2 = escribe_transcript("t_veci_md2.jsonl", MD,
                           [(INI_SEC, FIN_SEC - INI_SEC + 3)])
caso_v(u"markdown: sin leer la cabecera -> deny", "deny", MD, t_md2, "AGUJA_MD\n")

# --- Cada uno responde de lo suyo ----------------------------------------------
# A un subagente el harness le pasa el transcript del PADRE; sus Read van en
# <padre>/subagents/agent-<id>.jsonl, y el evento dice quien es en `agent_id`. Van los
# dos sentidos juntos: que el que leyo pueda editar, y que lo que leyo EL no autorice
# al padre. Con solo el primero, la tanda saldria en verde con el freno aflojado.
def con_subagente(nombre, ruta, cuando_padre, cuando_sub):
    tp = escribe_transcript(nombre + ".jsonl", ruta, [(1, 800), (801, 1600)],
                            cuando=cuando_padre)
    sub = os.path.join(os.path.splitext(tp)[0], "subagents")
    os.makedirs(sub, exist_ok=True)
    with io.open(os.path.join(sub, "agent-x.jsonl"), "w", encoding="utf-8") as f:
        for k, (off, lim) in enumerate(((1, 800), (801, 1600))):
            f.write(json.dumps({
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z",
                                           time.gmtime(cuando_sub + k)),
                "message": {"content": [{"type": "tool_use", "name": "Read",
                                         "input": {"file_path": ruta, "offset": off,
                                                   "limit": lim}}]}}) + "\n")
    return tp


SUBG = escribe_codigo("subg.py", 1600)
olvida(SUBG)
_mt_sub = os.path.getmtime(SUBG)
t_vig = con_subagente("t_subvig", SUBG, _mt_sub - 600, _mt_sub + 5)
caso(u"subagente con sus lecturas vigentes -> pasa", "pasa", SUBG, t_vig, agente="x")
caso(u"CONTROL: las mismas lecturas, pero edito YO -> deny", "deny", SUBG, t_vig)
io.open(os.path.join(os.path.splitext(t_vig)[0], "subagents", "agent-y.jsonl"), "w",
        encoding="utf-8").close()
caso(u"CONTROL: edita OTRO subagente que no leyo -> deny", "deny", SUBG, t_vig,
     agente="y")
caso(u"CONTROL: subagente tambien caducado -> deny", "deny", SUBG,
     con_subagente("t_subcad", SUBG, _mt_sub - 600, _mt_sub - 500), agente="x")
caso(u"subagente sin transcript propio: se miran todos -> pasa", "pasa", SUBG, t_vig,
     agente="no-existe")

# Y las escrituras. Leo yo entero y detras escribe un subagente de mi sesion: es otro.
DOS = escribe_codigo("dosmanos.py", 100)
olvida(DOS)
t_dos = escribe_transcript("t_dos.jsonl", DOS, [None],
                           cuando=os.path.getmtime(DOS) - 60)
time.sleep(0.02)
io.open(DOS, "a", encoding="utf-8").write("# lo escribe el subagente\n")
apunta(DOS, "Edit", quien({"session_id": SES, "agent_id": "x"}))
caso(u"CONTROL: escribe un subagente detras de mi lectura -> deny", "deny", DOS, t_dos)
apunta(DOS, "Edit", quien({"session_id": SES}))
caso(u"el mismo contenido, apuntado como mio -> pasa", "pasa", DOS, t_dos)

print("-" * 88)
print(u"%d casos · %d fallos" % (len(CASOS) + 2 + 10 + 8 + 7, fallos))
print("FIN-PRUEBA-HOOK" if not fallos else "HOOK MAL: no lo dejes puesto asi")
shutil.rmtree(BANCO, ignore_errors=True)
sys.exit(1 if fallos else 0)
