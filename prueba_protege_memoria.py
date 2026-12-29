# -*- coding: utf-8 -*-
r"""prueba_protege_memoria.py - que el freno de los ficheros protegidos frene, y que no estorbe.

Se comprueban las dos caras, que es lo que hace que un control valga:

  positivos   ordenes que SI escriben en lo protegido -> tienen que salir DENEGADAS
  negativos   ordenes que lo nombran pero solo LEEN, y trabajo normal -> tienen que PASAR

Y los frenos de Write/Edit con el permiso: cerrado, abierto y caducado.

Todo va en una carpeta temporal: un proyecto falso con su fichero de instrucciones,
una carpeta memory/ y un diario.md. El permiso, el registro y el estado tambien van
ahi, asi que la prueba no toca nada de fuera.

Doce casos escritos a mano dicen la verdad sobre doce ordenes y no predicen nada sobre
miles. Para eso esta --corpus: pasa el freno por las ordenes reales de tus
transcripts y dice cuantas pararia.

Uso:  python -I prueba_protege_memoria.py                    los dos lados
      python -I prueba_protege_memoria.py --corpus [PATRON]   ordenes reales; PATRON es
            por defecto ~/.claude/projects/*/*.jsonl. Lo protegido sale de
            PROTEGE_RUTAS, o del CLAUDE.md del cwd de cada orden, como en el hook.
"""
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

AQUI = os.path.dirname(os.path.abspath(__file__))
HOOK = os.path.join(AQUI, "protege_memoria.py")
sys.path.insert(0, AQUI)
from shells import SHELLS  # noqa: E402

RAIZ = PROY = MEM = DIARIO = INSTR = OTRA = ESTADO = PERMISO = LOG = None
ENV = {}


def monta():
    """El proyecto falso y el entorno del hook. Todo dentro de una carpeta temporal."""
    global RAIZ, PROY, MEM, DIARIO, INSTR, OTRA, ESTADO, PERMISO, LOG
    RAIZ = tempfile.mkdtemp(prefix="prueba_memoria_")
    PROY = os.path.join(RAIZ, "proyecto")
    MEM = os.path.join(PROY, "memory")
    DIARIO = os.path.join(PROY, "diario.md")
    INSTR = os.path.join(PROY, "CLAUDE.md")
    OTRA = os.path.join(RAIZ, "otra")
    ESTADO = os.path.join(RAIZ, "_estado")
    PERMISO = os.path.join(ESTADO, "permiso.txt")
    LOG = os.path.join(ESTADO, "cambios.log")
    for d in (MEM, OTRA, os.path.join(OTRA, "memory")):
        os.makedirs(d)
    for f, t in ((INSTR, "# instrucciones\n"), (DIARIO, "# diario\n"),
                 (os.path.join(MEM, "notas.md"), "# notas\n"),
                 (os.path.join(MEM, "reglas.md"), "# reglas\n")):
        with open(f, "w", encoding="utf-8") as fh:
            fh.write(t)
    ENV.update(PROTEGE_RUTAS=os.pathsep.join([MEM, DIARIO, INSTR]),
               PROTEGE_PERMISO=PERMISO, PROTEGE_LOG=LOG, GUARDRAILS_ESTADO=ESTADO)


def corre(ev, quita=()):
    """-> True si el hook DENIEGA ese evento."""
    env = dict(os.environ, **ENV)
    for k in quita:
        env.pop(k, None)
    r = subprocess.run([sys.executable, "-I", HOOK], input=json.dumps(ev).encode("utf-8"),
                       capture_output=True, timeout=30, env=env)
    sal = (r.stdout or b"").decode("utf-8", "replace")
    return '"permissionDecision": "deny"' in sal or '"permissionDecision":"deny"' in sal


def orden(cmd, herramienta="Bash", cwd=None):
    return {"tool_name": herramienta, "tool_input": {"command": cmd}, "cwd": cwd or PROY}


def casos_shell():
    """(deniega, orden, que se prueba, herramienta, cwd)."""
    barras = MEM.replace("\\", "/")
    fuera = os.path.join(OTRA, "loquesea.txt")
    bash = [
        # ---- POSITIVOS: rodean el freno y tienen que caer ----------------------------
        (True, 'python - <<EOF\nimport io\nio.open(r"%s","a").write("x")\nEOF' % DIARIO,
         "heredoc de python que escribe en el diario"),
        (True, 'echo hola >> %s' % DIARIO, "redireccion de shell al diario"),
        (True, 'echo x > "%s\\notas.md"' % MEM, "redireccion a un fichero de memoria"),
        (True, 'cp /tmp/a.md "%s/nueva.md"' % barras, "copiar dentro de memory"),
        (True, 'cp /tmp/%sorigen.md "%s/nueva.md"' % ("carpeta-honda/" * 10, barras),
         "copiar desde un origen largo: el destino queda lejos del cp"),
        (True, 'python -c \'open(r"%s","w").write("")\'' % INSTR,
         "python -c sobre el fichero de instrucciones"),
        (True, 'sed -i s/a/b/ %s' % DIARIO, "sed -i sobre el diario"),
        (True, 'powershell -Command "Set-Content %s x"' % DIARIO, "Set-Content de PowerShell"),
        (True, 'rm "%s\\reglas.md"' % MEM, "borrar una memoria"),
        (True, 'echo x >> memory/notas.md', "ruta relativa desde la carpeta del proyecto"),
        (True, 'powershell -Command "[IO.File]::WriteAllText(\'%s\', \'x\')"' % DIARIO,
         ".NET lanzado desde Bash"),
        # ---- NEGATIVOS: lo nombran y solo leen, o son trabajo normal -----------------
        (False, 'cat memory/notas.md', "leer por ruta relativa"),
        (False, 'grep -rn "del diario" %s' % DIARIO, "la palabra del, detras de una comilla"),
        (False, 'grep -n permiso %s' % DIARIO, "leer el diario con grep"),
        (False, 'ls -la %s' % MEM, "listar la carpeta de memoria"),
        (False, 'cat %s | head -20' % INSTR, "leer el fichero de instrucciones"),
        (False, 'wc -l %s\\*.md' % MEM, "contar lineas de las memorias"),
        (False, 'echo x > %s' % fuera, "escribir fuera"),
        (False, 'venv/Scripts/python.exe etapa.py idle', "una etapa cualquiera"),
        (False, 'git -C %s status' % OTRA, "git en otra carpeta"),
    ]
    ps = [
        (True, 'Set-Content -Path "%s\\notas.md" -Value x' % MEM, "Set-Content"),
        (True, 'Add-Content %s x' % DIARIO, "Add-Content"),
        (True, 'Clear-Content "%s"' % INSTR, "Clear-Content"),
        (True, '"x" | Out-File -FilePath %s' % DIARIO, "Out-File en una tuberia"),
        (True, 'Remove-Item "%s\\reglas.md"' % MEM, "Remove-Item"),
        (True, 'Get-ChildItem %s | ForEach-Object { Rename-Item $_ x }' % MEM,
         "cmdlet en un bloque"),
        (True, '[IO.File]::WriteAllText("%s", "x")' % DIARIO, ".NET: WriteAllText"),
        (True, '[System.IO.File]::AppendAllText("%s", "x")' % DIARIO, ".NET: AppendAllText"),
        (True, '(Get-Item "%s\\reglas.md").Delete()' % MEM, ".NET: FileInfo.Delete"),
        (True, 'del "%s\\reglas.md"' % MEM, "alias del"),
        (True, 'if ($true) { ri "%s\\reglas.md" }' % MEM, "alias en un bloque"),
        (True, 'echo x > %s' % DIARIO, "redireccion"),
        (True, "@'\nx\n'@ | Set-Content %s" % DIARIO, "here-string"),
        (True, '$p = "%s"; Set-Content $p x' % DIARIO, "ruta en una variable cercana"),
        (True, 'Set-Content memory\\notas.md x', "ruta relativa"),
        (False, 'Get-Content %s -Tail 12' % DIARIO, "leer el diario"),
        (False, 'Get-ChildItem %s' % MEM, "listar la memoria"),
        (False, 'Test-Path "%s"' % INSTR, "comprobar que existe"),
        (False, 'Select-String -Path %s\\*.md -Pattern "del diario"' % MEM,
         "buscar la palabra del"),
        (False, 'Get-Content memory\\notas.md', "leer por ruta relativa"),
        (False, 'Set-Content %s hola' % os.path.join(OTRA, "x.txt"), "escribir fuera"),
        (False, 'Get-CimInstance Win32_Process | Where-Object { $_.Name -eq "claude.exe" }',
         "trabajo normal"),
    ]
    # Scripts que se lanzan: el freno tiene que leer lo que se lanza.
    scripts = os.path.join(RAIZ, "scripts")
    os.makedirs(scripts)
    for nombre, texto in (("parche.ps1", 'Set-Content -Path "%s" -Value x\n' % DIARIO),
                          ("mide.ps1", "Write-Host hola\n"),
                          ("parchea.py", 'open(r"%s", "a").write("x")\n' % DIARIO),
                          ("lote.py", 'open("salida.txt", "w").write("hola")\n')):
        with open(os.path.join(scripts, nombre), "w", encoding="utf-8") as fh:
            fh.write(texto)
    j = lambda n: os.path.join(scripts, n)  # noqa: E731
    filas = [(e, c, q, "Bash", PROY) for e, c, q in bash]
    filas += [(e, c, q, "PowerShell", PROY) for e, c, q in ps]
    filas += [
        (True, '& "%s"' % j("parche.ps1"), "lanzar un .ps1 que escribe", "PowerShell", PROY),
        (False, '& "%s"' % j("mide.ps1"), "lanzar un .ps1 que no escribe", "PowerShell", PROY),
        (True, 'python "%s"' % j("parchea.py"), "lanzar un .py que escribe", "Bash", PROY),
        (False, 'python "%s" --persona demo' % j("lote.py"), "lanzar un .py que no escribe",
         "Bash", PROY),
        (True, 'python parchea.py', "un .py relativo al cwd que escribe", "Bash", scripts),
        (False, 'Set-Content memory\\x.md y', "otra carpeta memory, con otro cwd",
         "PowerShell", OTRA),
    ]
    return filas


def prueba():
    monta()
    try:
        bien = total = 0

        def marca(ok, sale, herramienta, que):
            nonlocal bien, total
            total += 1
            bien += bool(ok)
            print("  %-4s %-8s %-10s %s" % ("ok" if ok else "MAL",
                                            "DENIEGA" if sale else "pasa", herramienta, que))

        # 1) Ordenes de shell, sin permiso.
        for espera, cmd, que, herramienta, cwd in casos_shell():
            sale = corre(orden(cmd, herramienta, cwd))
            marca(sale == espera, sale, herramienta, que)

        # 2) Write y Edit sobre lo protegido, sin permiso.
        notas = os.path.join(MEM, "notas.md")
        ev = lambda h, r: {"tool_name": h, "tool_input": {"file_path": r}, "cwd": PROY}  # noqa: E731
        sale = corre(ev("Edit", notas))
        marca(sale, sale, "Edit", "editar una memoria sin permiso -> deniega")
        sale = corre(ev("Write", os.path.join(MEM, "nueva.md")))
        marca(sale, sale, "Write", "crear una memoria nueva sin permiso -> deniega")
        sale = corre(ev("Edit", os.path.join(OTRA, "x.py")))
        marca(not sale, sale, "Edit", "editar fuera de lo protegido -> pasa")

        # 3) Con el permiso abierto.
        os.makedirs(ESTADO, exist_ok=True)
        with open(PERMISO, "w", encoding="utf-8") as fh:
            fh.write("ok\n")
        sale = corre(ev("Edit", notas))
        marca(not sale, sale, "Edit", "con permiso vigente, editar una memoria -> pasa")
        sale = corre(orden('echo hola >> %s' % DIARIO))
        marca(not sale, sale, "Bash", "con permiso vigente, escribir el diario -> pasa")
        sale = corre(ev("Write", INSTR))
        marca(sale, sale, "Write", "Write sobre un protegido que existe -> deniega, ni con permiso")

        # 4) El permiso caducado es igual que no tenerlo.
        viejo = time.time() - 16 * 60
        os.utime(PERMISO, (viejo, viejo))
        sale = corre(ev("Edit", notas))
        marca(sale, sale, "Edit", "con el permiso caducado -> deniega")
        os.remove(PERMISO)

        # 5) Sin PROTEGE_RUTAS: protege el CLAUDE.md del proyecto (el cwd del evento).
        quita = ("PROTEGE_RUTAS", "CLAUDE_PROJECT_DIR")
        sale = corre(ev("Edit", INSTR), quita=quita)
        marca(sale, sale, "Edit", "por defecto, el fichero de instrucciones del proyecto -> deniega")
        sale = corre(ev("Edit", os.path.join(PROY, "otro.md")), quita=quita)
        marca(not sale, sale, "Edit", "por defecto, otro .md del proyecto -> pasa")

        # 6) Queda rastro de lo denegado.
        try:
            with open(LOG, encoding="utf-8") as fh:
                rastro = "DENEGADO" in fh.read()
        except OSError:
            rastro = False
        marca(rastro, rastro, "-", "el registro apunta lo denegado")

        print("\n  %d de %d" % (bien, total))
        return 0 if bien == total else 1
    finally:
        shutil.rmtree(RAIZ, ignore_errors=True)


def corpus(patron):
    """Cuantas ordenes REALES frenaria. Un freno que salta en el trabajo normal se
    aprende a ignorar, y entonces no existe."""
    import protege_memoria as PM
    ordenes = []
    for f in glob.glob(patron):
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                for linea in fh:
                    try:
                        ev = json.loads(linea)
                    except ValueError:
                        continue
                    cont = (ev.get("message") or {}).get("content")
                    if not isinstance(cont, list):
                        continue
                    for b in cont:
                        if (isinstance(b, dict) and b.get("type") == "tool_use"
                                and b.get("name") in SHELLS):
                            c = (b.get("input") or {}).get("command")
                            if c:
                                ordenes.append((c, b["name"], ev.get("cwd") or ""))
        except OSError:
            continue
    if not ordenes:
        # un cero puede ser un fallo de lectura: se dice, no se cuenta como bueno
        print("  NO HE PODIDO LEER EL CORPUS: 0 ordenes en %s" % patron)
        return 1
    marcados, sin_lista = [], 0
    for c, herramienta, cwd in ordenes:
        PM.configura({"cwd": cwd})
        if not (PM.PROTEGIDO_FICH or PM.PROTEGIDO_DIR):
            sin_lista += 1
            continue
        c = PM.con_rutas_enteras(c, cwd)
        mira = PM.escribe_en_ps if PM.habla_powershell(herramienta, c) else PM.escribe_en
        t = mira(c)
        if t:
            marcados.append((t, c))
    print("  ordenes en el corpus:            %d (PowerShell: %d)"
          % (len(ordenes), sum(1 for o in ordenes if o[1] == "PowerShell")))
    print("  sin nada protegido que mirar:    %d" % sin_lista)
    print("  las que este freno pararia:      %d" % len(marcados))
    for t, c in marcados[:12]:
        print("     %-28s %s" % (t if len(t) < 28 else t[-27:], c.replace("\n", " ")[:90]))
    return 0


if __name__ == "__main__":
    if "--corpus" in sys.argv:
        resto = [a for a in sys.argv[1:] if a != "--corpus"]
        sys.exit(corpus(resto[0] if resto else os.path.join(
            os.path.expanduser("~"), ".claude", "projects", "*", "*.jsonl")))
    sys.exit(prueba())
