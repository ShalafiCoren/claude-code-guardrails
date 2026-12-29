# -*- coding: utf-8 -*-
"""apunta_escritura.py - hook PostToolUse: deja constancia de COMO quedo un fichero
de codigo despues de que lo escriba esta sesion.

Existe por una sola razon: lee_entero.py necesita distinguir "el fichero ha cambiado
en disco" de "el fichero ha cambiado en disco PORQUE lo ha cambiado esta sesion". Sin
este apunte no puede: el mtime sube igual en los dos casos, y el freno mandaria a
releer el trabajo propio despues de cada Edit.

POR QUE EL SHA256 Y NO LA HORA. Comparar el mtime del fichero con la hora del ultimo
Edit es una ventana de tiempo, y una ventana se cuela: si otro proceso escribe justo
detras del Edit, su cambio pasa por propio y el freno deja de frenar sin decirlo. El
sha256 no tiene ese hueco, porque no compara CUANDO sino QUE: o el contenido en disco
es exactamente el que se dejo, o no lo es. Cuesta unos milisegundos por fichero.

DONDE. Un fichero JSON por ruta tocada, en <estado>/escrituras (ver rutas.py), con el
nombre sacado de un hash de la ruta. Uno por ruta y no uno global a proposito: dos
escrituras a la vez no se pueden pisar si no comparten fichero. Se escribe con
os.replace, asi que un corte a media escritura deja el anterior entero en vez de
medio JSON.

SI ESTE HOOK FALLA NO SE ROMPE NADA: lee_entero.py no encuentra registro, mia()
devuelve None y decide como si no hubiera apunte. El fallo cae del lado seguro
(releer de mas), nunca del de editar a ciegas.

    python -I apunta_escritura.py --prueba
"""

import io
import json
import os
import sys
import time

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# La prueba trabaja en una carpeta temporal propia. Se fija ANTES de importar
# lee_entero, porque REGISTRO se calcula al importar.
_BANCO = None
if __name__ == "__main__" and "--prueba" in sys.argv:
    import tempfile
    _BANCO = tempfile.mkdtemp(prefix="prueba_apunte_")
    os.environ["GUARDRAILS_ESTADO"] = os.path.join(_BANCO, "_estado")
    os.environ["LEE_ENTERO_RAICES"] = _BANCO

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lee_entero import (REGISTRO, es_codigo, fichero_registro, quien,  # noqa: E402
                        raices, sha_de)

ESCRIBEN = ("Edit", "MultiEdit", "Write")
# Un registro mas viejo que esto ya no sirve: su sesion se cerro hace dias y mia()
# lo rechazaria igual por el session_id. Se retira para que la carpeta no crezca
# sin fin. Solo toca ficheros de esta carpeta y con el formato de aqui dentro.
CADUCA = 7 * 24 * 3600


def crecimiento(inp, herramienta):
    """Cuantas lineas añade esta escritura, sacadas del propio encargo.

    Hace falta para un caso concreto: se edita un fichero GRANDE que se leyo por
    paginas, el Edit le mete 69 lineas, y la cobertura (que llegaba a la ultima linea
    de antes) se queda corta contra el total nuevo. Sin esto, el hook mandaria a
    releer exactamente las lineas que se acaban de escribir. En un fichero pequeño no
    pasa: un Read sin parametros cubre hasta el final.

    Se cuenta del old_string y el new_string, que es un dato exacto, y no restando
    totales, que mezclaria el crecimiento propio con el de otro. Con replace_all se
    devuelve 0: no se sabe cuantas veces sustituyo, y perdonar de menos solo cuesta
    una relectura mientras que perdonar de mas deja editar a ciegas.
    """
    if herramienta == "Write" or inp.get("replace_all"):
        return 0
    if herramienta == "Edit":
        pares = [(inp.get("old_string") or "", inp.get("new_string") or "")]
    else:
        pares = [((e or {}).get("old_string") or "", (e or {}).get("new_string") or "")
                 for e in (inp.get("edits") or [])]
    return sum(str(n).count("\n") - str(v).count("\n") for v, n in pares)


def apunta(ruta, herramienta, sesion, crecio=0):
    """Guarda como quedo el fichero. Devuelve el registro escrito, o None."""
    sha = sha_de(ruta)
    if not sha:
        return None
    try:
        with io.open(ruta, encoding="utf-8", errors="ignore") as f:
            lineas = sum(1 for _ in f)
    except OSError:
        return None
    destino = fichero_registro(ruta)
    # El crecimiento se ACUMULA dentro de la misma sesion: tres Edits seguidos que
    # meten 10 lineas cada uno dejan el fichero 30 mas largo que la ultima lectura.
    # Los negativos entran en la suma (un Edit que quita lineas descuenta), y solo
    # el total se acota a cero. Descartar el negativo antes de sumar dejaria un
    # acumulado mayor que el crecimiento real, o sea perdonando de mas.
    acumulado = int(crecio or 0)
    # «Escrito entero» es pegajoso dentro de la sesion: crear un fichero con Write y
    # luego editarlo no pierde el conocimiento del fichero entero. Es seguro porque
    # lo que autoriza no es esta bandera sola: `mia()` solo devuelve el registro si
    # el sha256 del disco sigue siendo el que se dejo. En cuanto entra otro, deja de
    # valer.
    entero = herramienta == "Write"
    try:
        with io.open(destino, encoding="utf-8") as f:
            previo = json.load(f)
        if previo.get("sesion") == sesion:
            acumulado += int(previo.get("crecio") or 0)
            entero = entero or bool(previo.get("entero"))
    except Exception:
        pass
    acumulado = max(acumulado, 0)
    reg = {"ruta": os.path.abspath(ruta),
           "sha": sha,
           "mtime": os.path.getmtime(ruta),
           "lineas": lineas,
           "crecio": acumulado,
           "entero": entero,
           "herramienta": herramienta,
           "sesion": sesion,
           "cuando": time.strftime("%Y-%m-%d %H:%M:%S")}
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    tmp = destino + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False)
    os.replace(tmp, destino)
    return reg


def olvida(ruta):
    """Quita el registro de esa ruta. Solo para los bancos de pruebas.

    Hace falta porque el crecimiento se acumula por sesion y los bancos usan una
    sesion FIJA: sin esto, cada corrida heredaria el acumulado de la anterior y un
    caso como «crecio 50 y solo 10 son propias» cambiaria de resultado a la quinta
    corrida. Una prueba que se pasa una sola vez no dice si arrastra estado.
    """
    try:
        os.remove(fichero_registro(ruta))
        return True
    except OSError:
        return False


def barre(ahora=None):
    """Retira los registros caducados. Devuelve cuantos ha quitado."""
    ahora = ahora or time.time()
    n = 0
    try:
        with os.scandir(REGISTRO) as it:
            for e in it:
                if not e.name.endswith(".json"):
                    continue
                try:
                    if ahora - e.stat().st_mtime < CADUCA:
                        continue
                    # Que sea de este hook y no algo que alguien dejo aqui.
                    with io.open(e.path, encoding="utf-8") as f:
                        if "sha" not in json.load(f):
                            continue
                    os.remove(e.path)
                    n += 1
                except Exception:
                    continue
    except Exception:
        pass
    return n


def lee_evento():
    """El evento del harness, decodificado como UTF-8 SIEMPRE. Ver lee_entero.py.

    Aqui `crecimiento()` cuenta saltos de linea del old/new_string, y un salto no se
    rompe al mal decodificar, asi que el numero aguantaria. Se lee igual para que
    todos los hooks lean la entrada de una sola manera y el control pueda exigirlo:
    una excepcion «este no lo necesita» es la que se olvida cuando el hook crece.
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
    if not ruta or not es_codigo(ruta, raices(d)) or not os.path.exists(ruta):
        return
    apunta(ruta, d.get("tool_name"), quien(d),
           crecimiento(inp, d.get("tool_name")))
    barre()


def prueba():
    """Control positivo y negativo del apunte, sin depender del harness.

    Los dos caminos, no solo el facil: que reconozca lo propio, y que deje de
    reconocerlo en cuanto lo toca otro. El segundo es el que importa, porque un
    freno que deja de frenar no avisa de que ha dejado de frenar.
    """
    import shutil
    from lee_entero import mia
    banco = _BANCO
    ruta = os.path.join(banco, "apunte.py")
    io.open(ruta, "w", encoding="utf-8").write("# uno\n# dos\n")
    fallos = casos = 0

    def marca(que, bien):
        nonlocal fallos, casos
        casos += 1
        fallos += 0 if bien else 1
        print(u"[%s] %s" % ("OK" if bien else "MAL", que))

    reg = apunta(ruta, "Write", "sesion-de-prueba")
    marca(u"apunta y deja el registro en disco", bool(reg) and
          os.path.exists(fichero_registro(ruta)))
    marca(u"lo reconoce como propio", mia(ruta, "sesion-de-prueba") is not None)
    marca(u"no lo da por propio en otra sesion", mia(ruta, "otra-sesion") is None)
    marca(u"sin session_id no vale", mia(ruta, "") is None)

    # CONTROL POSITIVO: escribe OTRO por fuera. Tiene que dejar de valer.
    time.sleep(0.02)
    io.open(ruta, "a", encoding="utf-8").write("# lo mete otro\n")
    marca(u"CONTROL: otro escribe por fuera -> deja de ser propio",
          mia(ruta, "sesion-de-prueba") is None)

    # Y el caso que enseña que compara contenido y no hora: se deshace el cambio
    # ajeno y el fichero vuelve a ser el que se dejo, con mtime nuevo.
    io.open(ruta, "w", encoding="utf-8").write("# uno\n# dos\n")
    marca(u"mismo contenido con mtime nuevo -> sigue siendo propio",
          mia(ruta, "sesion-de-prueba") is not None)

    # Un registro que apunta a otra ruta no vale, aunque el nombre case. La ruta
    # falsa va dentro del banco, para no dejar un huerfano que apunte fuera.
    p = fichero_registro(ruta)
    d = json.load(io.open(p, encoding="utf-8"))
    d["ruta"] = os.path.join(banco, "otro.py")
    json.dump(d, io.open(p, "w", encoding="utf-8"))
    marca(u"registro con otra ruta dentro -> no vale",
          mia(ruta, "sesion-de-prueba") is None)

    # El markdown entra en el freno. La lista de extensiones es UNA y se importa de
    # lee_entero.py, asi que el apunte la sigue sola. Se prueba el camino ENTERO, no
    # solo `es_codigo`: si el apunte no llegara a escribirse, `mia()` daria None y
    # cada Edit sobre un .md invalidaria la lectura y mandaria a releerlo.
    md = os.path.join(banco, "apunte.md")
    io.open(md, "w", encoding="utf-8").write("# titulo\ntexto\n")
    marca(u"un .md SI entra", es_codigo(md))
    olvida(md)
    marca(u"y se apunta de verdad", apunta(md, "Write", "sesion-md") is not None)
    marca(u"y mia() lo reconoce, o cada Edit mandaria a releerlo",
          mia(md, "sesion-md") is not None)

    # CONTROL NEGATIVO, para que «entra» no acabe significando «entra todo»: un .json
    # de datos sigue fuera. Editar datos a ciegas no crea dos cambios que peleen.
    js = os.path.join(banco, "apunte.json")
    io.open(js, "w", encoding="utf-8").write("{}\n")
    marca(u"un .json de datos sigue fuera", not es_codigo(js))

    # Y fuera de las raices no entra nada, aunque sea codigo.
    marca(u"un .py fuera de las raices no entra",
          not es_codigo(ruta, [os.path.normcase(os.path.join(banco, "otra-raiz"))]))

    # crecimiento(): cuantas lineas mete cada escritura, del propio encargo.
    e2 = {"old_string": "a\nb\n", "new_string": "a\nb\nc\nd\n"}
    marca(u"un Edit que mete 2 lineas cuenta 2",
          crecimiento(e2, "Edit") == 2)
    marca(u"un Edit que quita lineas cuenta negativo",
          crecimiento({"old_string": "a\nb\nc\n", "new_string": "a\n"}, "Edit") == -2)
    marca(u"un Edit que no cambia el numero cuenta 0",
          crecimiento({"old_string": "a\n", "new_string": "z\n"}, "Edit") == 0)
    marca(u"un MultiEdit suma sus trozos",
          crecimiento({"edits": [e2, e2]}, "MultiEdit") == 4)
    # replace_all no dice cuantas veces sustituyo: se devuelve 0 a proposito.
    # Perdonar de menos cuesta una relectura; perdonar de mas deja editar a ciegas.
    marca(u"con replace_all no se adivina: 0",
          crecimiento(dict(e2, replace_all=True), "Edit") == 0)
    marca(u"un Write no necesita crecimiento: 0",
          crecimiento({"content": "a\nb\n"}, "Write") == 0)

    # Y que se ACUMULE dentro de la misma sesion: tres Edits de 10 son 30.
    # Se olvida el registro primero: con una sesion fija, una corrida anterior
    # dejaria su acumulado en disco y esta prueba mediria la suma de las dos.
    acum = os.path.join(banco, "acumula.py")
    io.open(acum, "w", encoding="utf-8").write("# uno\n")
    olvida(acum)
    for _ in range(3):
        io.open(acum, "a", encoding="utf-8").write("# mas\n")
        reg = apunta(acum, "Edit", "sesion-acumula", 10)
    marca(u"tres Edits de 10 lineas acumulan 30", (reg or {}).get("crecio") == 30)
    io.open(acum, "a", encoding="utf-8").write("# otro\n")
    reg = apunta(acum, "Edit", "sesion-distinta", 10)
    marca(u"y otra sesion empieza de cero", (reg or {}).get("crecio") == 10)
    # Un Edit que QUITA lineas descuenta del acumulado, y el total nunca baja de 0.
    reg = apunta(acum, "Edit", "sesion-distinta", -4)
    marca(u"quitar 4 lineas deja el acumulado en 6", (reg or {}).get("crecio") == 6)
    reg = apunta(acum, "Edit", "sesion-distinta", -99)
    marca(u"y no baja de cero", (reg or {}).get("crecio") == 0)

    # «Escrito entero» sobrevive a los Edits de la misma sesion.
    peg = os.path.join(banco, "pegajoso.py")
    io.open(peg, "w", encoding="utf-8").write("# uno\n")
    olvida(peg)
    marca(u"un Write marca el fichero como entero",
          (apunta(peg, "Write", "sesion-peg") or {}).get("entero") is True)
    io.open(peg, "a", encoding="utf-8").write("# dos\n")
    marca(u"y un Edit detras NO lo pierde",
          (apunta(peg, "Edit", "sesion-peg") or {}).get("entero") is True)
    io.open(peg, "a", encoding="utf-8").write("# tres\n")
    marca(u"otra sesion empieza sin la bandera",
          (apunta(peg, "Edit", "sesion-peg-otra") or {}).get("entero") is False)

    # CONTROL POSITIVO: la bandera NO autoriza por si sola. Si entra otro, el sha deja
    # de casar y `mia()` devuelve None aunque `entero` siga puesto.
    apunta(peg, "Write", "sesion-peg2")
    time.sleep(0.02)
    io.open(peg, "a", encoding="utf-8").write("# lo mete OTRO\n")
    marca(u"CONTROL: con la bandera puesta, si entra otro deja de valer",
          mia(peg, "sesion-peg2") is None)

    # Lo que escribe un subagente es suyo, no de la sesion principal, aunque el
    # session_id sea el mismo.
    man = os.path.join(banco, "manos.py")
    io.open(man, "w", encoding="utf-8").write("# uno\n")
    yo, sub = {"session_id": "ses"}, {"session_id": "ses", "agent_id": "x"}
    apunta(man, "Edit", quien(sub))
    marca(u"lo que escribe un subagente lo reconoce el",
          mia(man, quien(sub)) is not None)
    marca(u"CONTROL: y no cuenta como de la sesion principal",
          mia(man, quien(yo)) is None)

    print("-" * 70)
    print(u"%d casos - %d fallos" % (casos, fallos))
    print("FIN-PRUEBA-APUNTE" if not fallos else "APUNTE MAL: no lo dejes puesto asi")
    shutil.rmtree(banco, ignore_errors=True)
    return fallos


if __name__ == "__main__":
    if "--prueba" in sys.argv:
        sys.exit(1 if prueba() else 0)
    main()
