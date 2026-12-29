# -*- coding: utf-8 -*-
"""limita_agentes.py - hook PreToolUse sobre Agent y Task: que los agentes no se multipliquen.

Cada subagente gasta cuota, y un subagente que lanza ayudantes multiplica el gasto sin que
la persona lo vea. Reglas:

  - Un subagente no lanza ayudantes. Puede lanzar un revisor, uno en toda su vida y de
    tipo Explore, que arranca con mucho menos contexto que uno general.
  - La sesión principal lanza los que quiera. Con LIMITA_TOPE (5) o más trabajando a la
    vez, se le recuerda el tope, sin frenar.

Estado: un fichero por agente en LIMITA_CASA, o <estado>/agentes (ver rutas.py). Dos
agentes a la vez no se pisan porque no comparten fichero.

    python -I limita_agentes.py --deja AGENTE N     ese agente puede lanzar N más
    python -I limita_agentes.py --prueba
"""
import glob
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rutas  # noqa: E402

CASA = os.environ.get("LIMITA_CASA") or rutas.estado("agentes")   # un fichero por agente: dos a la vez no se pisan
try:
    TOPE = int(os.environ.get("LIMITA_TOPE") or 5)
except ValueError:
    TOPE = 5


def lineas(f):
    try:
        with open(os.path.join(CASA, f), encoding="utf-8") as h:
            return [x.split()[-1] for x in h.read().splitlines() if x.strip()]
    except OSError:
        return []


def apunta(f, que):
    os.makedirs(CASA, exist_ok=True)
    with open(os.path.join(CASA, f), "a", encoding="utf-8") as h:
        h.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), que))


def mira(d):
    """None si puede lanzarlo; si no, el motivo."""
    quien, tipo = re.sub(r"\W", "", str(d.get("agent_id") or "")), (d.get("tool_input") or {}).get("subagent_type") or "general-purpose"
    if not quien or d.get("tool_name") not in ("Agent", "Task"):
        return None
    hechos = lineas(quien + ".lanzados")
    revisor = "Explore" in hechos
    if (tipo == "Explore" and not revisor) or len(hechos) - revisor < sum(map(int, lineas(quien + ".deja"))):
        apunta(quien + ".lanzados", tipo)
        return None
    return ("Un subagente no lanza ayudantes: hazlo tú. "
            + ("Tu revisor ya lo has gastado: la siguiente mirada es tuya. " if revisor else
               "Solo puedes lanzar un revisor, uno, con subagent_type Explore, y solo al entregar el trabajo. ")
            + "Si el encargo no cabe así, termina y díselo a la sesión principal.")


def vivos(d):
    """Cuántos agentes de esta sesión han escrito algo en los últimos 10 minutos."""
    fs = glob.glob(os.path.join(glob.escape(str(d.get("transcript_path") or "")[:-6]), "subagents", "agent-*.jsonl"))
    return sum(time.time() - os.path.getmtime(f) < 600 for f in fs)


def main():
    if "--prueba" in sys.argv:
        return prueba()
    if sys.argv[1:2] == ["--deja"]:
        apunta(re.sub(r"\W", "", sys.argv[2]) + ".deja", str(int(sys.argv[3])))
        print("%s puede lanzar %s más" % (sys.argv[2], sys.argv[3]))
        return 0
    try:
        d = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
        no = mira(d)
        s = {"permissionDecision": "deny", "permissionDecisionReason": no} if no else None
        if not s and not d.get("agent_id") and vivos(d) >= TOPE:
            s = {"additionalContext": "Han trabajado %d agentes en los últimos 10 minutos y el tope son %d. "
                                      "Si no es urgente, espera a que acabe uno." % (vivos(d), TOPE)}
    except (ValueError, OSError, AttributeError):            # una entrada rota no frena nada
        return 0
    if s:
        sys.stdout.buffer.write(json.dumps({"hookSpecificOutput": dict(s, hookEventName="PreToolUse")}, ensure_ascii=False).encode("utf-8"))
    return 0


def prueba():
    import subprocess
    import tempfile
    sin_ventana = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    mal = 0
    with tempfile.TemporaryDirectory() as c:
        ent, yo = dict(os.environ, LIMITA_CASA=c), [sys.executable, "-I", os.path.abspath(__file__)]

        def pide(tipo, agente="", crudo=None, que="Agent"):
            e = {"tool_name": que, "tool_input": dict({"prompt": "Míralo, ¿vale?"}, **({"subagent_type": tipo} if tipo else {}))}
            if agente:
                e["agent_id"] = agente
            r = subprocess.run(yo, input=json.dumps(e, ensure_ascii=False).encode("utf-8") if crudo is None else crudo,
                               env=ent, capture_output=True, creationflags=sin_ventana)
            return "roto" if r.returncode or r.stderr else r.stdout.decode("utf-8")

        def deja(n):
            return "" if subprocess.run(yo + ["--deja", "a1", str(n)], env=ent, capture_output=True,
                                        creationflags=sin_ventana).returncode == 0 else "roto"

        casos = [("un agente no lanza ayudantes", lambda: pide("general-purpose", "a1"), "díselo a la sesión principal"),
                 ("ni sin decir el tipo", lambda: pide("", "a1"), '"deny"'),
                 ("un revisor sí", lambda: pide("Explore", "a1"), ""),
                 ("el segundo revisor, no", lambda: pide("Explore", "a1"), "ya lo has gastado"),
                 ("otro agente tiene el suyo", lambda: pide("Explore", "b2"), ""),
                 ("con permiso, uno más", lambda: deja(1) or pide("general-purpose", "a1"), ""),
                 ("y ni uno más de los que dejó", lambda: pide("general-purpose", "a1"), '"deny"'),
                 ("la sesión principal, los que quiera", lambda: pide("general-purpose"), ""),
                 ("otra herramienta no se mira", lambda: pide("", "a1", que="Bash"), ""),
                 ("una entrada rota no frena", lambda: pide("", crudo=b"{"), "")]
        for n, f, quiero in casos:
            s = f()
            if not (quiero in s if quiero else s == ""):
                mal += 1
                print("MAL ", n, "->", s[:200])
    print("casos: %d de %d bien" % (len(casos) - mal, len(casos)))
    return 1 if mal else 0


if __name__ == "__main__":
    sys.exit(main())
