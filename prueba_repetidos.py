#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""prueba_repetidos.py - banco de repetidos.py.

Cada control tiene que parar el fallo REAL que lo motivo (sacado de ordenes reales, con
nombres, equipos y rutas cambiados) y dejar pasar el caso parecido que es legitimo. El
resto de casos sale de buscar a proposito formas de esquivarlo.

Las direcciones de la red de casa del control 22 se componen con lan(n), que da
192.168.0.n: el fichero no lleva escritas enteras direcciones de una red real.

    python -I prueba_repetidos.py
"""
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, AQUI)
_TMP = tempfile.mkdtemp(prefix="prueba_repetidos_")
os.environ["REPETIDOS_REGISTRO"] = os.path.join(_TMP, "registro.jsonl")
import repetidos  # noqa: E402

B, P, W, E = "Bash", "PowerShell", "Write", "Edit"
BAT = r"C:\x\lanza.bat"


def o(c):
    return {"command": c}


RED = "192.168.0."      # la red de casa del control 22


def lan(n):
    return RED + str(n)


PARA = [
    # 17 · BOM
    (17, "eventos de un servidor", B, o(r"""ssh casa@pc3 'powershell -c "mysql -e $q 2>$null | Out-File -FilePath C:\x\eventos.json -Encoding utf8"'""")),
    (17, "plan de una herramienta", P, o(r"""herramienta setup --dry-run --json 2>&1 | Out-File -Encoding utf8 'C:\x\pruebas\setup_plan.json'; "exit=$LASTEXITCODE" """)),
    (17, "ajustes de una web, con la ruta en una variable", B, o("ssh pc1 'powershell -c \"$c = \\\"C:\\web\\settings.json\\\"; $t = Get-Content $c -Raw; Set-Content $c $t -Encoding utf8 -NoNewline\"'")),
    (17, "lo mismo dentro de un .ps1", W, {"file_path": r"C:\x\guardar.ps1", "content": "$a | ConvertTo-Json -Depth 9 | Set-Content $dir\\settings.json -Encoding utf8\n"}),
    (17, "ruta entre parentesis", P, o(r"""Set-Content -Path ($e + "\logs\dia.jsonl") -Value "hola" -Encoding UTF8""")),
    (17, "sin -Encoding: ANSI, rompe tildes", P, o(r"$a | ConvertTo-Json | Set-Content ajustes.json")),
    (17, "redireccion", P, o(r"Get-Process | ConvertTo-Json > C:\tmp\procesos.json")),
    (17, "redireccion con espacios", P, o(r'$j > "C:\mi carpeta\a.json"')),
    (17, "redireccion que anade", P, o(r"$j >> C:\x\log.jsonl")),
    (17, "Out-File -Append en fichero nuevo", P, o(r"$j | Out-File C:\x\log.jsonl -Append -Encoding utf8")),
    (17, "desde echo", P, o("echo '{\"a\":1}' > a.json")),
    (17, "desde Write-Output", P, o("Write-Output '{\"a\":1}' | Out-File C:\\x\\a.json -Encoding utf8")),
    (17, "partida con acento grave", P, o("$j | Set-Content `\n  -Path C:\\x\\a.json `\n  -Encoding utf8")),
    (17, "PowerShell desde bash", B, o('powershell -Command "Get-Process | ConvertTo-Json > C:/x/p.json"')),
    # 20 · consola en pantalla
    (20, "prueba en PC1", B, o(r"""ssh PC1 'schtasks /create /tn Prueba /tr "C:\x\prueba.bat" /sc once /st 23:59 /f' 2>&1""")),
    (20, "render en PC1", B, o(r"""ssh -o BatchMode=yes pc1 "schtasks /create /tn Render /tr C:\x\render.bat /sc once /st 23:59 /f && schtasks /run /tn Render" 2>&1 | tr -d '\r'""")),
    (20, "servidor de casa", B, o(r"""ssh casa@pc3 "schtasks /Create /TN Vigia /TR \"cmd /c C:\x\vigia.bat\" /SC ONLOGON /RU casa /RL HIGHEST /IT /F" """)),
    (20, "cmdlet", P, o("$a = New-ScheduledTaskAction -Execute '%s'; Register-ScheduledTask -TaskName X -Action $a" % BAT)),
    (20, "cmdlet con el .bat de argumento", P, o("New-ScheduledTaskAction -Argument '/c %s' -Execute 'cmd.exe'" % BAT)),
    (20, "cmdlet con variable", P, o("$bat = '%s'; $a = New-ScheduledTaskAction -Execute $bat" % BAT)),
    (20, "partida en dos lineas", P, o("schtasks /create /tn X `\n  /tr %s /sc onlogon" % BAT)),
    (20, "cambiar una que existe", B, o(r"schtasks /change /tn X /tr 'C:\x\lanza.bat'")),
    # 28 · cerrar por nombre
    (28, "«zombies» de Chrome: mata tambien el del usuario", B, o(r"""powershell.exe -NoProfile -Command "Get-Process chrome -ErrorAction SilentlyContinue | Where-Object { \$_.MainWindowTitle -eq '' } | Stop-Process -Force -ErrorAction SilentlyContinue; 'chrome limpio'" 2>/dev/null""")),
    (28, "descarga", B, o(r"""powershell -NoProfile -Command "Stop-Process -Name curl -ErrorAction SilentlyContinue; Start-Sleep 2" """)),
    (28, "descarga, lado bash", B, o(r"""pkill -f "dl70b|Llama-3.3-70B" 2>/dev/null; sleep 2""")),
    (28, "dos servidores con el mismo ejecutable", B, o(r"""ssh server "taskkill /IM servidor.exe" """)),
    (28, "taskkill por filtro", B, o(r"""taskkill //F //FI "IMAGENAME eq python.exe" """)),
    (28, "por CIM", P, o("""Get-CimInstance Win32_Process -Filter "Name='curl.exe'" | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }""")),
    (28, "Where por nombre", P, o("Get-Process | Where-Object { $_.ProcessName -eq 'chrome' } | Stop-Process -Force")),
    (28, "Id sacado del nombre", P, o("Stop-Process -Id (Get-Process chrome).Id")),
    (28, "metodo Kill", P, o("(Get-Process chrome).Kill()")),
    (28, "variable", P, o("$p = Get-Process chrome\n$p | Stop-Process")),
    (28, "foreach", P, o("foreach ($p in Get-Process chrome) { $p.Kill() }")),
    (28, "salto tras la tuberia", P, o("Get-Process chrome |\n  Stop-Process")),
    (28, "pgrep dentro de kill", B, o("kill $(pgrep -f server.py)")),
    (28, "pgrep y xargs", B, o("pgrep chrome | xargs -r kill -9")),
    (28, "en un .sh", W, {"file_path": "/c/x/para.sh", "content": "#!/bin/bash\n# cierra\npkill -f server.py\n"}),
    (28, "tras un comentario con apostrofo", B, o("# kill it if it's still running\npkill -f server.py")),
    (28, "tras una ruta que acaba en barra", P, o("Write-Host 'C:\\tmp\\'; Stop-Process -Name chrome")),
    (28, "heredoc que se ejecuta", B, o("ssh server bash <<'EOF' > salida.log\npkill -f mapa\nEOF")),
    # 22 · IP del router
    (22, "equipo «apagado»", B, o(r"""ssh -o ConnectTimeout=8 yo@%s "echo vivo" """ % lan(25))),
    (22, "copia a otro equipo", B, o(r"""scp -q -o ConnectTimeout=15 informe.md yo@%s:C:/x/""" % lan(13))),
    (22, "config clavada", E, {"file_path": "/home/yo/.ssh/config", "old_string": "x", "new_string": "Host pc1\n    HostName %s\n" % lan(13)}),
    (22, "en bucle", B, o("for n in 25 70; do ssh yo@" + RED + "$n hostname; done")),
    (22, "tras una tuberia", B, o("printf '%s' \"$ps\" | ssh yo@" + lan(25) + " powershell -Command -")),
    (22, "scp -O", B, o("scp -O yo@%s:C:/x/a.png ." % lan(41))),
    (22, "partida en lineas", B, o("ssh \\\n  -o ConnectTimeout=8 \\\n  yo@%s 'hostname'" % lan(25))),
    (22, "en una variable", B, o("IP=%s; timeout 20 ssh yo@$IP hostname" % lan(25))),
    (22, "tunel", B, o("ssh -fNL 8188:127.0.0.1:8188 yo@%s" % lan(25))),
    # 15 · silenciar y anunciar
    (15, "copia que no copio", P, o(r"""foreach ($f in $l) { Copy-Item $f $dest -ErrorAction SilentlyContinue; $n++ }; Write-Host "devuelto $n fichero" """)),
    (15, "«ok» sin mirar", B, o(r"""ssh pc1 "powershell -c \"Stop-Process -Id 11716 -Force -ErrorAction SilentlyContinue; 'ok'\"" """)),
    (15, "«gen_server parado» con | head detras", B, o(r"""ssh pc2 "powershell -Command \"Get-NetTCPConnection -LocalPort 17600 -State Listen -EA SilentlyContinue | ForEach-Object { Stop-Process -Id \$_.OwningProcess -Force -EA SilentlyContinue }; Start-Sleep 3; 'gen_server parado'\"" 2>&1 | head -3""")),
    (15, "en bash", B, o('mv -f ux-qa.png "Output/.data/claude/" 2>/dev/null; echo ok')),
    (15, "copia en bash", B, o('cp a.txt /d/b/ 2>/dev/null; echo "copiado"')),
    (15, "silencio global", P, o("$ErrorActionPreference='SilentlyContinue'; Copy-Item a b; 'copiado'")),
    (15, "«detenido»", P, o("Stop-Process -Id 4120 -Force -EA SilentlyContinue; 'web channel server detenido'")),
    (15, "«borrado ok»", P, o("Remove-Item C:/x/a.png -Force -EA SilentlyContinue; 'borrado ok'")),
    # segunda vuelta: lo que aun escapaba a los adversarios
    (17, "Join-Path en una variable, de un .ps1 real", W, {"file_path": "a.ps1", "content": "$f = Join-Path $PSScriptRoot 'ajustes.json'\n$a | ConvertTo-Json | Set-Content $f -Encoding utf8\n"}),
    (17, "quitar el BOM y seguir leyendo sin -Encoding rompe las tildes", W, {"file_path": "nuevo.ps1", "content": "$f = Join-Path $PSScriptRoot 'ajustes.json'\n$a = Get-Content $f -Raw | ConvertFrom-Json\n$a.titulo = 'x'\n[IO.File]::WriteAllText($f, ($a | ConvertTo-Json), (New-Object Text.UTF8Encoding $false))\n"}),
    (28, "guion guardado en una variable", B, o("PS=$(cat <<'EOF'\nStop-Process -Name explorer -Force\nEOF\n)\nprintf '%s' \"$PS\" | ssh pc1 powershell -Command -")),
    (28, "guion escrito con printf", B, o("printf '%s\\n' 'Get-Process python | Stop-Process -Force' > jstop.ps1")),
    (28, "dentro de un aviso", B, o('echo "cerrado: $(taskkill //F //IM node.exe 2>&1)"')),
    (28, "nombre en un bucle", P, o("foreach ($n in 'Cyan','node') { Get-Process $n -EA SilentlyContinue | Stop-Process -Force }")),
    (28, "wmic", B, o("wmic process where \"name='python.exe'\" delete")),
    (28, "alias kill de PowerShell", P, o("kill -Name chrome -Force")),
    (22, "lista de equipos", B, o('for h in "yo@%s" "yo@%s"; do timeout 12 ssh -o BatchMode=yes $h hostname; done' % (lan(70), lan(122)))),
    (22, "dentro de un aviso", B, o('echo "PC1: $(ssh -o ConnectTimeout=8 yo@%s hostname 2>&1)"' % lan(25))),
    (22, "equipo de salto", B, o("ssh -J yo@%s pc1" % lan(1))),
    # excepciones que no valen
    (28, "excepcion sin motivo", B, o("pkill -f mi_prueba  # permitido:28")),
    (28, "la comilla de cierre no es un motivo", B, o('ssh pc1 "pkill -f server.py # permitido:28"')),
    (28, "copiar el hueco del mensaje no es un motivo", B, o("pkill -f server.py  # permitido:28 <motivo>")),
    (28, "un motivo no tapa dos casos", B, o("taskkill //IM chrome.exe //F; pkill -f mi_prueba_74  # permitido:28 mi_prueba_74 es mio")),
]

PASA = [
    ("17 ascii", P, o(r"'{}' | Out-File -FilePath C:\x\_prueba.json -Encoding ascii -NoNewline")),
    ("17 la redireccion de bash no mete BOM", B, o("curl -s http://127.0.0.1:8792/api/tasks > tareas.json")),
    ("17 la redireccion de cmd tampoco", P, o(r'cmd /c "herramienta setup --json > C:\x\plan.json"')),
    ("17 ni la de la maquina remota", P, o("ssh pc2 'curl -s http://127.0.0.1/x > /tmp/a.json'")),
    ("17 PowerShell 7 no mete BOM", B, o("pwsh -c '$a | ConvertTo-Json | Set-Content a.json'")),
    ("17 fichero de texto", P, o("'hola' | Set-Content notas.txt -Encoding utf8")),
    ("17 el .json va en el contenido", P, o("Set-Content notas.txt -Value 'editar config.json a mano'")),
    ("17 contar un json en un txt", P, o("Set-Content n.txt -Value (Get-Content a.json).Count")),
    ("17 errores a un json", P, o("node x.js 2> errores.json")),
    ("17 busqueda del patron", B, o("grep -rn 'Set-Content .*json' tools/")),
    ("17 forma buena", P, o(r"[IO.File]::WriteAllText('C:\x\a.json', $t, (New-Object Text.UTF8Encoding $false))")),
    ("17 comentario en un .ps1", W, {"file_path": "a.ps1", "content": "# no usar Set-Content a.json\n<# ni\n Set-Content b.json #>\nGet-Date\n"}),
    ("17 lee con UTF8 y escribe sin BOM", W, {"file_path": "nuevo.ps1", "content": "$f = Join-Path $PSScriptRoot 'ajustes.json'\n$a = Get-Content $f -Raw -Encoding UTF8 | ConvertFrom-Json\n[IO.File]::WriteAllText($f, ($a | ConvertTo-Json), (New-Object Text.UTF8Encoding $false))\n"}),
    ("17 documentacion", W, {"file_path": "guia.md", "content": "Nunca `Set-Content a.json`.\n"}),
    ("20 SYSTEM no pinta", B, o(r"""ssh server "schtasks /create /tn Prueba /tr C:\x\prueba.bat /sc once /st 23:58 /ru SYSTEM /f" """)),
    ("20 SYSTEM en minusculas, con cmdlet", P, o(r"Register-ScheduledTask -TaskName X -User 'nt authority\system' -Action (New-ScheduledTaskAction -Execute 'C:\x\lanza.bat')")),
    ("20 sin sesion interactiva", P, o(r"schtasks /create /tn Casa /tr C:\x\lanza.bat /sc daily /ru usuario /np")),
    ("20 por un .vbs oculto", P, o(r"""schtasks /create /tn Casa /tr "wscript.exe C:\x\oculto.vbs C:\x\lanza.bat" /sc onlogon /f""")),
    ("20 cmdlet con .vbs", P, o(r"""New-ScheduledTaskAction -Execute 'wscript.exe' -Argument '"C:\x\oculto.vbs" "C:\x\lanza.bat"'""")),
    ("20 conhost sin ventana", P, o(r"New-ScheduledTaskAction -Execute 'conhost.exe' -Argument '--headless cmd /c C:\x\l.bat'")),
    ("20 pythonw directo", P, o(r"""schtasks /create /tn Casa /tr "C:\py\pythonw.exe C:\x\t.py" /sc onlogon /f""")),
    ("20 lanzar una que ya existe", B, o("ssh pc1 'schtasks /run /tn Render'")),
    ("28 por PID", P, o("Stop-Process -Id 7436 -Force")),
    ("28 PID con taskkill", B, o("ssh pc1 'taskkill /PID 4120 /T'")),
    ("28 PID desde el puerto", P, o("Stop-Process -Id (Get-NetTCPConnection -LocalPort 8099 -State Listen).OwningProcess")),
    ("28 filtra por ruta", P, o(r"Get-Process javaw,java | Where-Object { $_.Path -like 'C:\x\lector\*' } | Stop-Process")),
    ("28 filtra por ruta en un if", P, o("""Get-CimInstance Win32_Process -Filter "Name='servidor.exe'" | ForEach-Object { if ($_.ExecutablePath -like '*principal*') { Stop-Process -Id $_.ProcessId -Force } }""")),
    ("28 filtra por linea de orden", P, o("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*panel-watch*' } | ForEach-Object { Stop-Process -Id $_.ProcessId }")),
    ("28 filtra por PID", P, o("Get-Process node | Where-Object { $_.Id -eq 13676 } | Stop-Process")),
    ("28 hijos de un PID", B, o("pkill -P 4120")),
    ("28 el patron lleva el puerto", B, o('pkill -f "http.server 8799" 2>/dev/null; python -m http.server 8799 &')),
    ("20 con clave y sin /it no pinta", B, o(r"""ssh pc1 'schtasks /create /tn Copia /tr "C:\x\copia.bat" /sc daily /st 03:00 /ru copias /rp x /f'""")),
    ("28 solo mirar", P, o("Get-Process python | Select-Object Id, StartTime")),
    ("28 solo preguntar si existe", B, o("command -v pkill taskkill")),
    ("28 texto de una ficha", B, o("cat > ficha.md <<'EOF'\nUn `taskkill /IM servidor.exe` mata los dos.\nEOF")),
    ("28 ficha escrita desde python", B, o("python - <<'EOF'\nopen('f.md','a').write('Un taskkill /IM servidor.exe mata los dos')\nEOF")),
    ("28 here-string a un .md", P, o("@'\nNunca pkill -f x\nni Stop-Process -Name y\n'@ | Set-Content guia.md")),
    ("28 mensaje de commit", B, o('git add -A && git commit -m "docs: no usar taskkill /IM ni pkill -f x"')),
    ("28 cuerpo de un PR", B, o('gh pr create --title x --body "ya no usa pkill -f server.py"')),
    ("28 buscar en el historial", B, o("git log -S 'pkill -f server' --oneline; cat tools/*.ps1 | grep -n 'taskkill /IM'")),
    ("28 comentario", B, o("ls  # no usar pkill -f x")),
    ("22 por nombre", B, o("ssh pc1 'hostname'")),
    ("22 una IP que no reparte el router", B, o("scp a.txt casa@203.0.113.5:C:/x/")),
    ("22 la IP no es el destino", B, o(r"""ssh -o ConnectTimeout=10 PC1 "powershell -c \"Test-NetConnection -ComputerName %s -Port 22\"" """ % lan(61))),
    ("22 tunel hacia un equipo de la otra red", B, o("ssh -N -L 8010:%s:8000 pc1" % lan(50))),
    ("22 regla de cortafuegos", B, o("ssh pc2 'netsh advfirewall firewall add rule name=P dir=in action=allow remoteip=%s/16'" % lan(0))),
    ("22 config con motivo", E, {"file_path": "/home/yo/.ssh/config", "new_string": "# permitido:22 el router siempre es .1\nHost router\n  HostName %s\n" % lan(1)}),
    ("15 silencia y luego comprueba", B, o(r"""ssh pc1 "powershell -c \"Stop-Process -Id 5 -Force -EA SilentlyContinue; Start-Sleep 3; 'puerto tras apagar: ' + @(Get-NetTCPConnection -LocalPort 8188 -EA SilentlyContinue).Count\"" """)),
    ("15 comprueba por HTTP", P, o("Stop-Process -Id 31784 -EA SilentlyContinue; Start-Sleep 2; 'parado. comfy responde: ' + $(try { (Invoke-WebRequest 'http://127.0.0.1:8188/').StatusCode } catch { 'no' })")),
    ("15 anuncia otra cosa, no silenciada", P, o("Get-Service X | Stop-Service -EA SilentlyContinue; Start-Service X; Write-Output 'arrancado'")),
    ("15 crear carpeta y compilar", P, o("New-Item -ItemType Directory C:\\x\\out -EA SilentlyContinue | Out-Null; python build.py; Write-Host 'hecho'")),
    ("15 encadenado con &&", B, o("cp a b 2>/dev/null && echo copiado")),
    ("15 comprueba con ls", B, o("mv a.png b/ 2>/dev/null; ls b/; echo ok")),
    ("15 limpiar un temporal", P, o("Remove-Item $tmp -ErrorAction SilentlyContinue; 'ok'")),
    ("excepcion con motivo", B, o("pkill -f mi_prueba_7431  # permitido:28 nombre unico, lo he lanzado yo")),
    ("orden vacia", B, o("")),
    ("comillas sin cerrar", B, o("echo 'hola")),
    ("otra herramienta", "Read", {"file_path": "a.ps1"}),
]

# ---------------------------------------------------------------- controles 1, 3, 30 y 27
# Cada caso que tiene que parar sale de una orden real, con nombres y rutas cambiados.
ENC = base64.b64encode("Start-Process python -ArgumentList 'C:\\x\\sirve.py' -WindowStyle Hidden".encode("utf-16-le")).decode()
PARA += [
    # 1 · proceso largo lanzado por ssh
    (1, "ollama create", B, o(r'''ssh pc1 "cd C:/juez && ollama create juez -f Modelfile" 2>&1 | tail -12''')),
    (1, "ollama create dentro de powershell", B, o(r'''ssh pc1 "powershell -NoProfile -Command \"cd C:/juez; ollama create juez -f Modelfile 2>&1 | Select-Object -Last 6 | Out-String\"" 2>&1 | tail -10''')),
    (1, "ollama create con la salida en una variable", B, o(r'''ssh pc1 "powershell -NoProfile -Command \"\$o = & ollama create libre -f \$mf 2>&1 | Out-String; 'exit=' + \$LASTEXITCODE\"" 2>&1''')),
    (1, "ollama pull por su ruta", B, o(r'''ssh -o ConnectTimeout=10 pc2 "\"%LOCALAPPDATA%\Programs\Ollama\ollama.exe\" pull qwen2.5:7b" 2>&1 | tail -8''')),
    (1, "guion suelto con Start-Process: no sobrevive", B, o(r'''ssh pc2 "powershell -NoProfile -Command \"Start-Process powershell -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File','C:\x\hashes.ps1' -WindowStyle Hidden; 'lanzado'\"" 2>&1 | tail -2''')),
    (1, "entrenamiento suelto", B, o(r'''ssh pc1 "powershell -NoProfile -Command \"Start-Process powershell -ArgumentList '-NoProfile','-File','C:/mt/entrena.ps1' -WindowStyle Hidden\"" && echo "lanzado" && sleep 45''')),
    (1, "servidor web suelto, tras parar el anterior", B, o(r'''ssh pc1 "powershell -NoProfile -Command \"Stop-Process -Id 4120 -Force; Start-Sleep -Seconds 3; Start-Process node -ArgumentList 'server.js' -WorkingDirectory 'C:/x/web' -WindowStyle Hidden -RedirectStandardOutput 'C:/x/out.log'\""''')),
    (1, "start /b de cmd", B, o(r'''ssh pc2 'cd /d "C:\x\comfy" & start "comfy" /b .\python_embeded\python.exe -s ComfyUI\main.py --port 8188 > C:\x\comfy.log 2>&1' 2>&1 | head -5''')),
    (1, "panel con start /B", B, o(r'''ssh -n casa@pc3 "cd C:\x\panel && start /B python panel_server.py > C:\x\panel_out.log 2>&1 & ping -n 4 127.0.0.1 >nul" 2>&1''')),
    (1, "descarga de un checkpoint", B, o(r'''B=C:/x/models; ssh pc2 "curl -sL --create-dirs -A \"Mozilla/5.0\" \"https://huggingface.co/org/z/resolve/main/z_image_bf16.safetensors\" -o \"$B/diffusion_models/z_image_bf16.safetensors\"" 2>&1 | tail -2''')),
    (1, "descarga de un gguf dentro de powershell", B, o(r'''ssh pc2 'powershell -NoProfile -Command "New-Item -ItemType Directory -Force C:\x\models | Out-Null; curl.exe -sL -o C:\x\models\Qwen-Q4_K_M.gguf https://huggingface.co/org/q/resolve/main/Qwen-Q4_K_M.gguf"' ''')),
    (1, "descarga con Invoke-WebRequest", B, o(r'''ssh PC1 'powershell -NoProfile -c "$d=\"C:\x\tmp\modelo.safetensors\"; Invoke-WebRequest -Uri \"https://example.com/api/download/models/1\" -OutFile $d -UseBasicParsing"' ''')),
    (1, "Start-Process en un EncodedCommand", B, o('ssh pc2 "powershell -NoProfile -EncodedCommand %s"' % ENC)),
    (1, "descarga con hf", B, o('ssh pc2 "hf download org/modelo --local-dir C:/x/models"')),
    (1, "Start-Job", B, o(r'''ssh pc1 'powershell -c "Start-Job { python C:\x\largo.py }"' ''')),
    (1, "desde la herramienta PowerShell", P, o(r'''ssh pc1 "ollama pull qwen2.5:7b"''')),
    (1, "excepcion sin motivo", B, o('ssh pc1 "ollama pull qwen2.5:7b"  # permitido:1')),
    # 3 · tamano por la entrada de directorio de un fichero que se escribe
    (3, "espera a que el tamano deje de cambiar", B, o(r'''f="C:/x/Win11.iso"; prev=-1; while true; do sz=$(powershell -NoProfile -Command "if(Test-Path '$f'){(Get-Item '$f').Length}else{0}" 2>/dev/null | tr -d '\r'); if [ "$sz" = "$prev" ]; then echo LISTA; break; fi; prev=$sz; sleep 25; done''')),
    (3, "sondeo de un checkpoint que baja", B, o(r'''for i in $(seq 1 90); do sleep 30; info=$(ssh pc2 "powershell -Command \"[math]::Round((Get-Item 'C:\x\ckpt.safetensors').Length/1GB,2)\"" 2>/dev/null); echo "[$((i*30))s] $info"; done''')),
    (3, "until hasta el tamano esperado", B, o(r'''n=0; until ssh pc1 "powershell -NoProfile -Command \"(Get-Item 'C:/x/model.safetensors' -EA SilentlyContinue).Length\"" 2>/dev/null | grep -q "^13432141000" || [ $n -ge 34 ]; do sleep 20; n=$((n+1)); done''')),
    (3, "dos lecturas con una espera en medio", B, o(r'''ssh PC1 'powershell -NoProfile -c "$p=\"C:\x\modelo.bin\"; $a=(Get-Item $p).Length; Start-Sleep 20; $b=(Get-Item $p).Length; Write-Output (\"velocidad=\"+(($b-$a)/20))"' 2>&1''')),
    (3, "fichero .parcial", B, o(r'''ssh PC1 'powershell -NoProfile -c "$f=\"C:\x\modelo.safetensors.parcial\"; if (Test-Path $f) { Write-Output (\"parcial: \"+[math]::Round((Get-Item $f).Length/1GB,2)+\" GB de 6.46\") }"' 2>&1''')),
    (3, "bucle de PowerShell", P, o("while ($true) { (Get-Item C:\\x\\descarga.gguf).Length; Start-Sleep 30 }")),
    (3, "dos lecturas en PowerShell", P, o("$f = 'C:\\x\\a.gguf'\n$a = (Get-Item $f).Length\nStart-Sleep 10\n$b = (Get-Item $f).Length\n$b - $a")),
    (3, "Get-ChildItem con Select en un bucle", P, o("1..20 | ForEach-Object { Get-ChildItem C:\\x\\modelo.gguf | Select-Object Name,Length; Start-Sleep 15 }")),
    (3, "for con Start-Sleep", P, o("for ($i=0; $i -lt 40; $i++) { Start-Sleep 15; 'van ' + (gi C:\\x\\a.iso).Length }")),
    (3, "en un .ps1 vigia", W, {"file_path": "vigia.ps1", "content": "while ($true) {\n  $n = (Get-Item $destino).Length\n  Add-Content vigia.log $n\n  Start-Sleep 60\n}\n"}),
    (3, "excepcion sin motivo", P, o("while ($true) { (Get-Item C:\\x\\d.gguf).Length; Start-Sleep 30 }  # permitido:3")),
    # 30 · parche que viaja con rutas de Windows
    (30, "literal sin r: escribe un retroceso en el fichero", B, o("python - <<'EOF'\np='nota.md'\ns=open(p,encoding='utf-8').read()\nadd='''\n- Carpeta comun **C:\\base\\** (logs y juegos).\n'''\nopen(p,'w',encoding='utf-8').write(s.rstrip()+add)\nprint('memoria actualizada')\nEOF")),
    (30, "replace sin assert: el fichero queda igual", B, o("python - \"$SCR/panel.py\" <<'PY'\nimport io, sys\np = sys.argv[1]\ns = io.open(p, encoding='utf-8').read()\n\n# --- 1. motor ---\ns = s.replace(\n  'MYSQL = r\"C:\\\\base\\\\wow\\\\mysql\\\\bin\\\\mysql.exe\"',\n  'MYSQL = r\"C:\\\\base\\\\wow\\\\spp\\\\bin\\\\mysql.exe\"', 1)\n\n# --- 2. servicios ---\nancla = 'def servicios'\n\n\n\nassert ancla in s\nio.open(p, 'w', encoding='utf-8').write(s)\nprint('panel parcheado')\nPY")),
    (30, "arreglo sin assert", B, o("python - <<'EOF'\np='nota.md'\ns=open(p,encoding='utf-8').read()\ns=s.replace('Carpeta comun **C:','Carpeta comun **C:\\\\base').replace('C:\\\\base\\\\base','C:\\\\base')\nopen(p,'w',encoding='utf-8').write(s)\nEOF")),
    (30, "literal crudo pero sin assert", B, o("python - <<'PYEOF'\nimport io\np = 'render.py'\ns = io.open(p, encoding='utf-8').read()\ns = s.replace(r'OBJ = r\"C:\\x\\ana_a.obj\"',\n              r'OBJ = r\"C:\\x\\ana_b.obj\"')\nio.open(p, 'w', encoding='utf-8').write(s)\nPYEOF")),
    (30, "ruta con tabulador en python -c", B, o("python -c \"open('lanza.bat','w').write('cd C:\\tools\\nueva')\"")),
    (30, "por ssh", B, o("ssh server python - <<'EOF'\np = 'C:/x/lanza.bat'\ns = open(p).read()\ns = s.replace(r'C:\\juez\\a', r'C:\\nuevo\\a')\nopen(p, 'w').write(s)\nEOF")),
    (30, "parcheador escrito a un .py para copiarlo", B, o("cat > /tmp/parche.py <<'EOF'\nt = open('C:/x/t.bat').read()\nt = t.replace('C:\\\\juez', 'C:\\\\nuevo\\\\juez')\nopen('C:/x/t.bat', 'w').write(t)\nEOF\nscp /tmp/parche.py pc1:C:/x/")),
    (30, "re.sub", B, o("python - <<'EOF'\nimport re\ns = open('a.ps1').read()\ns = re.sub(r'C:\\\\i2l', r'C:\\\\nuevo\\\\i2l', s)\nopen('a.ps1', 'w').write(s)\nEOF")),
    (30, "here-string de PowerShell a python", P, o("@'\ns = open('a.bat').read()\ns = s.replace('C:\\\\juez', 'C:\\\\nuevo')\nopen('a.bat', 'w').write(s)\n'@ | python -")),
    (30, "excepcion sin motivo", B, o("python - <<'EOF'\ns = open('a.bat').read()\ns = s.replace(r'C:\\juez', r'C:\\nuevo')  # permitido:30\nopen('a.bat', 'w').write(s)\nEOF")),
    # 27 · ruta pegada sin separador
    (27, "ClientDatammaps: «no existe» con miles de ficheros dentro", B, o(r'''ssh server 'powershell -NoProfile -Command "$cd=\"C:\base\wow\ClientData\"; $mm = Get-ChildItem ($cd+\"mmaps\") -File; $mm.Count"' ''')),
    (27, "Test-Path con la ruta pegada", B, o(r'''ssh pc1 'powershell -NoProfile -c "$a=\"C:\x\data\default-user\"; \"devuelto: \" + (Test-Path ($a+\"characters\\PRUEBA.png\"))"' ''')),
    (27, "comprueba un nodo", B, o(r'''ssh pc1 'powershell -c "$cn=\"C:\x\ComfyUI\custom_nodes\"; Write-Output (\"nodo: \" + (Test-Path ($cn+\"ComfyUI_IPAdapter_plus\")))"' ''')),
    (27, "con comillas escapadas para bash", B, o(r'''ssh pc2 "powershell -Command \"\$m='C:\x\models'; Get-ChildItem (\$m+'checkpoints') | Select-Object -Expand Name\""''')),
    (27, "con espacios alrededor del mas", P, o("$m = 'C:\\comfy\\models'\nGet-ChildItem ($m + 'checkpoints')")),
    (27, "dentro de una cadena mayor", P, o("$base = 'C:\\Juegos Casa'\n$t = 'sh.ShellExecute ' + $base + 'Ragnarok\\Setup.exe'")),
    (27, "en un .ps1", W, {"file_path": "mira.ps1", "content": "$cd = 'C:\\base\\wow\\ClientData'\nif (-not (Test-Path ($cd+'mmaps'))) { 'mmaps NO EXISTE' }\n"}),
    (27, "excepcion sin motivo", P, o("$m = 'C:\\comfy\\models'; Test-Path ($m + 'loras')  # permitido:27")),
]

PASA += [
    ("1 por tarea programada: el remedio", B, o(r'''ssh pc1 'schtasks /create /tn Baja /tr "C:\py\pythonw.exe C:\x\baja.py" /sc once /st 23:59 /f && schtasks /run /tn Baja' ''')),
    ("1 la tarea lleva dentro la orden larga", B, o(r'''ssh pc1 'schtasks /create /tn Crea /tr "wscript.exe C:\x\oculto.vbs ollama create juez -f C:\x\Modelfile" /sc once /st 23:59 /f' ''')),
    ("1 instalador con -Wait", B, o(r'''ssh pc1 "powershell -NoProfile -Command \"Start-Process -FilePath 'C:\x\Setup.exe' -ArgumentList '/S' -Wait; Test-Path 'C:\Program Files\X'\""''')),
    ("1 espera al proceso", B, o(r'''ssh pc1 'powershell -c "$p = Start-Process C:\x\a.exe -PassThru; $p.WaitForExit(); $p.ExitCode"' ''')),
    ("1 WMI lo crea fuera de la sesion", B, o(r'''ssh pc2 "powershell -NoProfile -Command \"Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine='cmd /c C:\x\python.exe C:\x\main.py > C:\x\log.txt 2>&1'} | Out-Null\""''')),
    ("1 en esta maquina, sin ssh", P, o("Start-Process pythonw -ArgumentList 'C:\\x\\sirve.py' -WindowStyle Hidden")),
    ("1 ollama en esta maquina", B, o("ollama pull qwen2.5:7b")),
    ("1 cabeceras de un checkpoint", B, o(r'''ssh pc2 "curl -sIL https://huggingface.co/org/c/resolve/main/model.fp16.safetensors -o NUL -w 'http=%{http_code}'"''')),
    ("1 prueba con tope de tiempo", B, o(r'''ssh pc2 "powershell -c \"curl.exe -L --max-time 35 --connect-timeout 10 -o C:\x\t.gguf https://huggingface.co/org/g/resolve/main/mmproj.gguf\""''')),
    ("1 cabeceras con Invoke-WebRequest", B, o(r'''ssh PC1 'powershell -c "Invoke-WebRequest -Uri https://x.co/m.safetensors -Method Head -UseBasicParsing"' ''')),
    ("1 abrir una direccion", B, o(r'''ssh pc1 'start "" http://localhost:8011/pagina.html' ''')),
    ("1 ollama list", B, o('ssh pc1 "ollama list"')),
    ("1 una API, no pesos", B, o('ssh pc1 "curl -s http://127.0.0.1:8188/system_stats"')),
    ("1 bajar un instalador pequeno", B, o(r'''ssh server "curl.exe -L -o C:\x\7zsetup.exe https://www.7-zip.org/a/7z2408-x64.exe"''')),
    ("1 lanzar la tarea que ya existe", B, o("ssh pc1 'schtasks /run /tn Entrena'")),
    ("1 texto de una ficha", B, o("cat > ficha.md <<'EOF'\nUn `ssh pc1 \"ollama create juez\"` muere al cerrar la sesion; tampoco vale Start-Process.\nEOF")),
    ("1 mensaje de commit", B, o('git commit -m "docs: ssh pc1 ollama create muere; usar schtasks"')),
    ("1 buscar el patron", B, o("grep -rn 'ssh pc1 .*Start-Process' tools/")),
    ("1 con motivo: sonda de 7 s", B, o(r'''ssh casa@pc3 "powershell -NoProfile -Command \"Start-Process 'C:\x\sonda.exe' -RedirectStandardOutput 'C:\x\s.out' -WindowStyle Hidden; Start-Sleep 7; Get-Content 'C:\x\s.out'\""  # permitido:1 sonda de siete segundos, que muera con la sesion''')),
    ("3 tamano de un fichero terminado", P, o("'bytes: ' + (Get-Item C:\\x\\informe.html).Length")),
    ("3 tras copiarlo", B, o(r'''scp a.html pc1:C:/x/a.html && ssh pc1 "powershell -NoProfile -Command \"(Get-Item C:\x\a.html).Length\"" && ls -l a.html''')),
    ("3 tras una descarga que ya acabo", P, o("Invoke-WebRequest -Uri $url -OutFile $dst -UseBasicParsing\nWrite-Output ('descargado: ' + (Get-Item $dst).Length + ' bytes')")),
    ("3 con FileStream en el bucle: el remedio", P, o("while ($true) { $s = [System.IO.File]::Open($f,'Open','Read','ReadWrite'); $s.Length; $s.Close(); Start-Sleep 30 }")),
    ("3 FileStream con Get-Item de respaldo", P, o("while ($true) { try { $fs=[System.IO.File]::Open($p,'Open','Read','ReadWrite'); $l=$fs.Length; $fs.Close() } catch { $l=(Get-Item $p).Length }; $l; Start-Sleep 30 }")),
    ("3 suma de una carpeta en un bucle", P, o("while ($true) { (Get-ChildItem C:\\x\\out -Recurse | Measure-Object Length -Sum).Sum; Start-Sleep 60 }")),
    ("3 contar ficheros en un bucle", P, o("while ($true) { (Get-ChildItem C:\\x\\out).Count; Start-Sleep 30 }")),
    ("3 bucle que lee la cola de un log", P, o("while ($true) { Get-Content C:\\x\\a.log -Tail 1; Start-Sleep 5 }")),
    ("3 dos ficheros distintos con una espera", P, o("$a = (Get-Item C:\\x\\a.png).Length; Start-Sleep 2; $b = (Get-Item C:\\x\\b.png).Length")),
    ("3 longitud de un texto en un bucle", P, o("$t = Get-Content a.txt -Raw; foreach ($i in 1..3) { $t.Length; Start-Sleep 1 }")),
    ("3 bucle de bash sin lectura de tamano", B, o("for i in 1 2 3; do ssh pc1 'powershell -c \"Get-Date\"'; sleep 5; done; ssh pc1 'powershell -c \"(Get-Item C:\\x\\a.txt).Length\"'")),
    ("3 texto de una ficha", B, o("cat > ficha.md <<'EOF'\nNo midas con `while ($true) { (Get-Item $f).Length; Start-Sleep 5 }`.\nEOF")),
    ("3 con motivo", P, o("while ($true) { (Get-Item C:\\x\\foto.png).Length; Start-Sleep 4 }  # permitido:3 solo espero a que aparezca, el tamano me da igual")),
    ("30 con assert", B, o("python - <<'EOF'\nimport io\np = 'render.py'\ns = io.open(p, encoding='utf-8').read()\ns2 = s.replace(r'OBJ = r\"C:\\x\\ana_a.obj\"',\n               r'OBJ = r\"C:\\x\\ana_b.obj\"')\nassert s2 != s, 'no encontre OBJ'\nio.open(p, 'w', encoding='utf-8').write(s2)\nEOF")),
    ("30 con chr(92): el remedio", B, o("python - \"$SCR/panel.py\" <<'PY'\nimport io, sys\nB = chr(92)\np = sys.argv[1]\ns = io.open(p, encoding='utf-8').read()\nviejo = 'C:' + B + 'base' + B + 'wow'\nassert viejo in s, 'no casa'\ns = s.replace(viejo, 'C:' + B + 'base' + B + 'spp')\nio.open(p, 'w', encoding='utf-8').write(s)\nPY")),
    ("30 assert en un bucle de cambios", B, o("python - <<'PY'\ncambios = [(r\"$d = 'C:\\base\\legion'\", r\"$d = 'C:\\base\\spp'\")]\ns = open('g.ps1').read()\nfor viejo, nuevo in cambios:\n    assert viejo in s, 'NO CASA: ' + viejo[:50]\n    s = s.replace(viejo, nuevo)\nopen('g.ps1', 'w').write(s)\nPY")),
    ("30 comprueba con if ... in", B, o("python - <<'EOF'\ns = open('a.md', encoding='utf-8').read()\ns = s.replace(r'`C:\\x\\viejo.ps1`', r'`C:\\x\\nuevo.ps1`')\nopen('a.md', 'w', encoding='utf-8').write(s)\nprint('ok' if 'nuevo.ps1' in s else 'FALLO')\nEOF")),
    ("30 reemplazo sin rutas de Windows", B, o("python - <<'EOF'\ns = open('a.html').read()\ns = s.replace('APAGADO', 'BORRADO')\nopen('a.html', 'w').write(s)\nEOF")),
    ("30 rutas con barra normal", B, o("python - <<'EOF'\ns = open('a.bat').read()\ns = s.replace('C:/juez/a', 'C:/nuevo/a')\nopen('a.bat', 'w').write(s)\nEOF")),
    ("30 solo lee", B, o("python -c \"print(open(r'C:\\base\\a.txt').read()[:80])\"")),
    ("30 literal crudo que abre y escribe, sin reemplazar", B, o("python - <<'EOF'\np = r'C:\\base\\tmp\\a.txt'\nopen(p, 'w', encoding='utf-8').write('hola')\nEOF")),
    ("30 barras dobladas en un literal normal, sin reemplazar", B, o("python - <<'EOF'\nopen('a.md', 'a', encoding='utf-8').write('copia en `C:\\\\base\\\\tmp`\\n')\nEOF")),
    ("30 salto de linea tras los dos puntos", B, o("python -c \"open('a.txt','w').write('Disco C:\\nLibre: 3 GB')\"")),
    ("30 el reemplazo va en un comentario", B, o("python - <<'EOF'\n# antes: s = s.replace('C:\\base', 'C:\\spp')\nopen('a.txt', 'w').write('x')\nEOF")),
    ("30 documentacion en un .md", B, o("cat > nota.md <<'EOF'\ns = s.replace('C:\\base', 'C:\\spp') falla callado; open(p,'w').write(s)\nEOF")),
    ("30 .Replace de PowerShell para recortar", B, o(r'''ssh server 'powershell -c "Get-ChildItem C:\base\x -Recurse | ForEach-Object { $_.FullName.Replace(\"C:\base\x\",\"\") }"' ''')),
    ("30 arreglo de bytes", B, o("python3 - <<'EOF'\nb = open('n.md','rb').read()\nb = b.replace(b'C:\\x08ase', b'C:' + b'\\x5c' + b'base')\nopen('n.md','wb').write(b)\nprint(b.count(b'\\x08'))\nEOF")),
    ("30 un .py escrito con Write no viaja", W, {"file_path": "C:\\x\\parche.py", "content": "s = open('a').read()\ns = s.replace('C:\\\\a', 'C:\\\\b')\nopen('a', 'w').write(s)\n"}),
    ("30 con motivo", B, o("python - <<'EOF'\ns = open('a.bat').read()\ns = s.replace(r'C:\\juez', r'C:\\nuevo')  # permitido:30 da igual si no estaba, es una limpieza\nopen('a.bat', 'w').write(s)\nEOF")),
    ("27 la carpeta acaba en barra", B, o(r'''ssh pc2 "powershell -Command \"\$i='C:\x\ComfyUI\input\'; 'imagen: '+(Test-Path (\$i+'master.png'))\""''')),
    ("27 el nombre empieza por barra", B, o(r'''ssh pc2 "powershell -Command \"\$m='C:\x\models'; curl.exe -L -o (\$m+'\vae\wan.bin') https://x.co/wan.bin --max-time 30\""''')),
    ("27 Join-Path: el remedio", P, o("$cd = 'C:\\base\\wow\\ClientData'; Get-ChildItem (Join-Path $cd 'mmaps')")),
    ("27 dentro de comillas con barra", P, o("$cd = 'C:\\base\\wow\\ClientData'; Get-ChildItem \"$cd\\mmaps\"")),
    ("27 sufijo de copia", P, o("$f = 'C:\\x\\lanza.bat'; Copy-Item $f ($f + '.bak-viejo')")),
    ("27 sufijo con guion bajo", P, o("$o = 'C:\\x\\output'; $d = $o + '_draining'; Move-Item $o $d")),
    ("27 sumar numeros", P, o("$n = 3; $n + 1; $i+1")),
    ("27 texto, no ruta", P, o("$s = 'hola'; Write-Output ($s + 'mundo')")),
    ("27 una URL", P, o("$b = 'https://huggingface.co/org/m/resolve/main/'; curl.exe -L -o a.gguf ($b+'a.gguf')")),
    ("27 la carpeta no se asigna aqui", P, o("Test-Path ($dir + 'a.txt')")),
    ("27 la carpeta sale de una orden", P, o("$d = Join-Path $PSScriptRoot 'x'; Test-Path ($d + 'a.txt')")),
    ("27 con motivo", P, o("$f = 'C:\\x\\informe'; Copy-Item a.txt ($f + '2026.txt')  # permitido:27 es un sufijo del nombre, no una carpeta")),
]

# ---------------------------------------------------------------- control 28, el nombre del programa en la linea de orden
# Dos agentes tienen cada uno su con_turno.py. Si uno corta el suyo por el nombre, se lleva tambien la espera
# del otro. Ordenes reales, recortadas.
CIM = "Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' %s } | ForEach-Object { '{0}|{1}' -f $_.ProcessId,$_.CommandLine }"
PARA += [
    (28, "corta su espera por el nombre del programa", B, o("python -I - <<'EOF'\nimport subprocess\nr=subprocess.run(['powershell','-NoProfile','-Command',\"%s\"],capture_output=True,text=True)\nfor x in r.stdout.splitlines():\n    subprocess.run(['taskkill','/PID',x.split('|')[0],'/T','/F'])\nEOF" % (CIM % "-and $_.CommandLine -like '*con_turno.py*'"))),
    (28, "se lleva la espera de turno de otro agente", B, o("python -I - <<'EOF'\nimport subprocess\nr=subprocess.run(['powershell','-NoProfile','-Command',\"%s\"],capture_output=True,text=True)\nfor x in r.stdout.splitlines():\n    p,c=x.split('|',1)\n    if 'con_turno.py' in c: print('corto',p,subprocess.run(['taskkill','/PID',p,'/T','/F']).returncode)\nEOF" % (CIM % ""))),
    (28, "con un argumento detras", B, o("python -I - <<'EOF'\nimport subprocess\nr=subprocess.run(['powershell','-NoProfile','-Command',\"Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*con_turno.py*musica*' } | ForEach-Object { $_.ProcessId }\"],capture_output=True,text=True)\nfor x in r.stdout.split(): subprocess.run(['taskkill','/PID',x,'/T','/F'])\nEOF")),
    (28, "lo mismo en PowerShell", P, o("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*con_turno.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }")),
    (28, "con -match", P, o("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'con_turno\\.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId }")),
    (28, "con WQL y Terminate", P, o("""Get-CimInstance Win32_Process -Filter "CommandLine like '%con_turno.py%'" | Invoke-CimMethod -MethodName Terminate""")),
    (28, "excepcion sin motivo", P, o("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*sirve.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId }  # permitido:28")),
]

PASA += [
    ("28 ruta entera del programa", P, o(r"Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*C:\x\trabajo\musica\con_turno.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId }")),
    ("28 la carpeta delante del programa", P, o(r"Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*musica\con_turno.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId }")),
    ("28 ruta con barra normal desde python", B, o("python -I - <<'EOF'\nimport subprocess\nr=subprocess.run(['powershell','-NoProfile','-Command',\"%s\"],capture_output=True,text=True)\nfor x in r.stdout.splitlines(): subprocess.run(['taskkill','/PID',x.split('|')[0],'/T','/F'])\nEOF" % (CIM % "-and $_.CommandLine -like '*C:/x/musica/con_turno.py*'"))),
    ("28 el programa y un argumento con ruta", P, o("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*con_turno.py*C:/x/materiales/plan.txt*' } | ForEach-Object { Stop-Process -Id $_.ProcessId }")),
    ("28 el PID guardado al lanzarlo: el remedio", B, o("python -I - <<'EOF'\nimport json,subprocess\nd=json.load(open('C:/x/cadena.json'))\nsubprocess.run(['taskkill','/PID',str(d['pid']),'/T','/F'])\nEOF")),
    ("28 solo mirar quien lleva el programa", P, o("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*con_turno.py*' } | Select-Object ProcessId, CommandLine")),
    ("28 -notlike excluye", P, o("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -notlike '*con_turno.py*' -and $_.ProcessId -eq 4120 } | ForEach-Object { Stop-Process -Id $_.ProcessId }")),
    ("28 texto de una ficha", B, o("cat > ficha.md <<'EOF'\nNo cortes con -like '*con_turno.py*' y taskkill: corta por el PID.\nEOF")),
    ("28 con motivo", P, o("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*sirve_7431.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId }  # permitido:28 nombre unico, lo he lanzado yo")),
    ("28 comprueba que el PID sigue siendo su programa", P, o("""$p = Get-CimInstance Win32_Process -Filter "ProcessId=12364"; if ($p -and $p.CommandLine -match 'como_normal\\.py .*setup\\.log') { & taskkill /PID 12364 /F } else { 'ya no esta' }""")),
    ("28 corta un PID escrito y luego mira si queda alguno", P, o("taskkill /PID 25240 /T /F; Start-Sleep 1; Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'banco\\.py' } | Select-Object ProcessId")),
]


def por_tuberia(entrada):
    t = time.perf_counter()
    p = subprocess.run([sys.executable, "-I", os.path.join(AQUI, "repetidos.py")], input=entrada, capture_output=True, timeout=20)
    return p.returncode, p.stdout.decode("utf-8"), p.stderr.decode("utf-8", "replace"), (time.perf_counter() - t) * 1000


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    mal = []
    for fila, que, h, ent in PARA:
        r = repetidos.revisa(h, ent)
        if not r or r[0] != fila:
            mal.append("DEJA PASAR  control %d · %s -> %s" % (fila, que, r and r[0]))
    for que, h, ent in PASA:
        r = repetidos.revisa(h, ent)
        if r:
            mal.append("PARA DE MAS  %s -> control %d: %s" % (que, r[0], r[1][0][:90]))
    # una edicion se juzga con el fichero entero: para lo que anade, no lo que ya estaba
    f = os.path.join(_TMP, "guardar.ps1")
    with open(f, "w", encoding="utf-8") as h:
        h.write("$f = 'C:\\x\\ajustes.json'\n$a = Get-Content $f -Raw | ConvertFrom-Json\n$a | ConvertTo-Json | Set-Content $f -Encoding utf8\nWrite-Host 'guardado'\n")
    e = {"file_path": f, "old_string": "Write-Host 'guardado'", "new_string": "Write-Host 'listo'"}
    if repetidos.revisa(E, e):
        mal.append("EDICION  culpa al cambio de algo que ya estaba")
    e = {"file_path": f, "old_string": "$a | ConvertTo-Json | Set-Content $f -Encoding utf8", "new_string": "[IO.File]::WriteAllText($f, ($a | ConvertTo-Json), (New-Object Text.UTF8Encoding $false))"}
    if (repetidos.revisa(E, e) or [0])[0] != 17:
        mal.append("EDICION  no ve que la lectura que queda fuera del cambio rompe las tildes")
    # tal y como lo llama Claude Code: JSON en UTF-8 por la entrada, con tildes
    rc, sale, err, ms = por_tuberia(json.dumps({"tool_name": P, "tool_input": o("$a | Set-Content 'C:\\año\\ajustes.json' -Encoding utf8")}, ensure_ascii=False).encode("utf-8"))
    try:
        s = json.loads(sale)["hookSpecificOutput"]
        bien = rc == 0 and s["permissionDecision"] == "deny" and "año" in s["permissionDecisionReason"] and "WriteAllText" in s["permissionDecisionReason"]
    except Exception:
        bien = False
    if not bien:
        mal.append("TUBERIA  no para o pierde las tildes: rc=%s %s %s" % (rc, sale[:200], err[-200:]))
    for que, ent in (("JSON roto", b"{no"), ("entrada vacia", b""), ("sin orden", b'{"tool_name":"Bash"}'), ("orden que no es texto", b'{"tool_name":"Bash","tool_input":{"command":7}}')):
        rc, sale, err, _ = por_tuberia(ent)
        if rc or sale or err:
            mal.append("TUBERIA  %s: rc=%s %s %s" % (que, rc, sale[:80], err[-120:]))
    rc, sale, err, _ = por_tuberia(b'{"tool_name":"Bash","tool_input":{"command":"pkill -f x\\ud83d"}}')
    if rc or err or "deny" not in sale:
        mal.append("TUBERIA  caracter suelto: rc=%s %s" % (rc, err[-160:]))
    # tiempo: ni lo enorme ni lo retorcido lo atascan
    for que, h, ent in (("tuberia larguisima", P, o("Get-Process x | a | " * 1500)), ("5.000 copias silenciadas", W, {"file_path": "a.ps1", "content": "Copy-Item a b -EA SilentlyContinue\n" * 5000}),
                        ("comillas y parentesis", B, o("(" * 3000 + "'" + "\"a" * 3000)), ("300 KB", W, {"file_path": "a.ps1", "content": "Get-Process a | Stop-Process -Id 3\n" * 9000})):
        t = time.perf_counter()
        repetidos.revisa(h, ent)
        if time.perf_counter() - t > 1.5:
            mal.append("LENTO  %s: %.1f s" % (que, time.perf_counter() - t))
    # un control que revienta deja pasar su fila, lo apunta y no apaga a los demas
    sanos = list(repetidos.CONTROLES)
    repetidos.CONTROLES[:] = [(c[0], (lambda v, va: 1 // 0) if c[0] == 1 else c[1], c[2], c[3]) for c in sanos]
    try:
        roto = repetidos.revisa(B, o('ssh pc1 "ollama pull x"'))
        otro = repetidos.revisa(B, o("pkill -f server.py"))
    except Exception as e:
        roto, otro = "excepcion %r" % e, None
    repetidos.CONTROLES[:] = sanos
    if roto is not None or (otro or [0])[0] != 28:
        mal.append("CONTROL ROTO  no deja pasar (%s) o apaga a los demas (%s)" % (roto, otro and otro[0]))
    reg = [json.loads(x) for x in open(os.environ["REPETIDOS_REGISTRO"], encoding="utf-8")]
    if not any(x["que"] == "fallo_interno" and x["fila"] == 1 and "ZeroDivision" in x["trozo"] for x in reg):
        mal.append("REGISTRO  el control roto no queda apuntado con su fila")
    if {"parado", "fallo_interno", "excepcion"} - {x["que"] for x in reg}:
        mal.append("REGISTRO  falta algo de parado, fallo_interno o excepcion")
    total = len(PARA) + len(PASA) + 15
    print("\n".join(mal) if mal else "todo en verde")
    print("%d de %d · %d fallos que tiene que parar, %d casos legitimos, 2 ediciones, 6 por tuberia, 4 de tiempo, 2 de control roto, 1 registro · %.0f ms por llamada"
          % (total - len(mal), total, len(PARA), len(PASA), ms))
    shutil.rmtree(_TMP, ignore_errors=True)
    return 1 if mal else 0


if __name__ == "__main__":
    sys.exit(main())
