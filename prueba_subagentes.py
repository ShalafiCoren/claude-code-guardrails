# -*- coding: utf-8 -*-
"""Control de `lee_entero.py` con subagentes.

Un freno de seguridad no se toca sin probar que SIGUE FRENANDO. Cinco casos, y los
dos primeros y el ultimo son los que importan: si el hook deja de denegar cuando nadie
ha leido, el freno esta roto y da igual lo bien que funcione lo demas.

  1. nadie ha leido nada                      -> DENIEGA
  2. leido a medias por un subagente          -> DENIEGA (y dice que tramo falta)
  3. leido ENTERO por el padre                -> PERMITE
  4. leido ENTERO por el SUBAGENTE que edita  -> PERMITE
  5. leido por un subagente, y edita el padre -> DENIEGA

El caso 5 es el que impide que lo leido por un subagente autorice al padre.

Se alimenta el hook por stdin, igual que lo hace el harness. Todo va en una carpeta
temporal que se borra al acabar.

    python -I prueba_subagentes.py
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lee_entero.py")


def linea_read(ruta, offset=None, limit=None, cuando=None):
    inp = {"file_path": ruta}
    if offset is not None:
        inp["offset"] = offset
    if limit is not None:
        inp["limit"] = limit
    return json.dumps({
        "timestamp": cuando,
        "message": {"content": [{"type": "tool_use", "name": "Read", "input": inp}]},
    }, ensure_ascii=False)


def corre(banco, transcript, ruta, agente=None):
    """Lo que devuelve el hook: '' si deja pasar, o el motivo de la denegacion."""
    ev = {"tool_name": "Edit", "tool_input": {"file_path": ruta},
          "transcript_path": transcript}
    if agente:
        ev["agent_id"] = agente
    entrada = json.dumps(ev)
    # El banco es la raiz del freno y tambien su carpeta de estado.
    env = dict(os.environ, LEE_ENTERO_RAICES=banco,
               GUARDRAILS_ESTADO=os.path.join(banco, "_estado"))
    p = subprocess.run([sys.executable, "-I", HOOK], input=entrada.encode("utf-8"),
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    salida = p.stdout.decode("utf-8", "replace").strip()
    if not salida:
        return ""
    try:
        d = json.loads(salida)
        h = d.get("hookSpecificOutput") or {}
        return "%s: %s" % (h.get("permissionDecision"),
                           h.get("permissionDecisionReason", "")[:70])
    except Exception:
        return "salida rara: " + salida[:80]


def main():
    banco = tempfile.mkdtemp(prefix="prueba_subagentes_")
    os.makedirs(os.path.join(banco, "sesion", "subagents"))
    objetivo = os.path.join(banco, "cobaya.py")
    io.open(objetivo, "w", encoding="utf-8").write(
        u"# fichero de prueba del hook\n" * 40)
    lineas = sum(1 for _ in io.open(objetivo, encoding="utf-8"))
    # el hook descarta lo leido ANTES del ultimo cambio del fichero
    despues = time.strftime("%Y-%m-%dT%H:%M:%S+00:00",
                            time.gmtime(os.path.getmtime(objetivo) + 30))
    padre = os.path.join(banco, "sesion.jsonl")
    sub = os.path.join(banco, "sesion", "subagents", "agent-aprueba.jsonl")

    def escribe(fichero, *ls):
        io.open(fichero, "w", encoding="utf-8").write("\n".join(ls) + ("\n" if ls else ""))

    casos = []

    escribe(padre)
    escribe(sub)
    casos.append(("1. nadie ha leido", "deny", corre(banco, padre, objetivo)))

    escribe(sub, linea_read(objetivo, offset=1, limit=10, cuando=despues))
    casos.append(("2. subagente leyo 10 de %d" % lineas, "deny",
                  corre(banco, padre, objetivo, "aprueba")))

    escribe(padre, linea_read(objetivo, cuando=despues))
    escribe(sub)
    casos.append(("3. el padre leyo entero", "pasa", corre(banco, padre, objetivo)))

    escribe(padre)
    escribe(sub, linea_read(objetivo, cuando=despues))
    casos.append(("4. el SUBAGENTE leyo entero", "pasa",
                  corre(banco, padre, objetivo, "aprueba")))
    casos.append(("5. leyo el subagente, edita el padre", "deny",
                  corre(banco, padre, objetivo)))

    print("fichero de prueba: %d lineas\n" % lineas)
    fallos = 0
    for nombre, espera, salida in casos:
        ok = (espera == "deny" and salida.startswith("deny")) or \
             (espera == "pasa" and salida == "")
        fallos += not ok
        print("  %s  %-37s espera %-4s -> %s"
              % ("OK  " if ok else "FALLA", nombre, espera, salida or "(deja pasar)"))
    print("\n%d de %d" % (len(casos) - fallos, len(casos)))
    shutil.rmtree(banco, ignore_errors=True)
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
