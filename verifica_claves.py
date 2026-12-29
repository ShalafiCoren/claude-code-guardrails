# -*- coding: utf-8 -*-
"""verifica_claves.py - mira si un repositorio git tiene una credencial DENTRO de un fichero versionado.

Se mide el contenido, no el nombre del fichero: un detector por nombre marca un fichero
que solo LEE la clave de otro sitio, y deja pasar una clave escrita dentro de un fichero
con nombre inocente.

    python -I verifica_claves.py [CARPETA ...]   repositorios a revisar (por defecto, el cwd)
    python -I verifica_claves.py --control       comprueba que el detector sabe ver una clave

Sale con 1 si encuentra algo, con 2 si no ha podido revisar ningun repositorio, y con 0
si todo esta limpio. No imprime la linea encontrada: solo fichero, numero de linea y tipo.

No es un hook: es una comprobacion para lanzar a mano, desde un pre-commit o desde un
banco de pruebas.
"""
import os
import re
import subprocess
import sys

# Patrones de credencial de VERDAD: una asignacion con un valor con pinta de clave.
PATRONES = [
    (r'(?i)\b(password|passwd|clave|secret|api[_-]?key|token)\b\s*[:=]\s*["\']([^"\'\s]{8,})["\']',
     "asignacion de clave con valor"),
    (r"(?i)\bAuthorization\s*[:=]\s*[\"']?(Bearer|Basic)\s+\S{16,}", "cabecera Authorization con credencial"),
    (r"\bAKIA[0-9A-Z]{16}\b", "clave de AWS"),
    (r"\bghp_[A-Za-z0-9]{30,}\b", "token de GitHub"),
    (r"\bsk-[A-Za-z0-9]{20,}\b", "clave de OpenAI"),
    (r"-----BEGIN (RSA |OPENSSH |EC |DSA )?PRIVATE KEY-----", "clave privada"),
]

# Lo que NO es un secreto aunque lo parezca: ejemplos, plantillas y nombres de campo.
#
# Y el marcador NO-ES-SECRETO. Sin el, este fichero se detecta A SI MISMO: sus cadenas de
# control positivo son claves falsas puestas a proposito, y en cuanto entran en git saltan
# como hallazgo. La salida no es una excepcion para este fichero (eso lo dejaria ciego)
# sino un marcador que puede usar cualquiera en una linea de ejemplo.
#
# El precio, dicho: quien escriba el marcador esconde esa linea del detector. Es el
# mismo trato que `# nosec` de bandit. Se acepta porque el marcador se ve al leer el
# codigo, y una credencial escondida a mano se veria igual.
INOCENTE = re.compile(
    r"(?i)(NO-ES-SECRETO|<clave>|<usuario>|your[_-]?key|ejemplo|example|placeholder|xxxx|\.\.\.|"
    r"\bc\[|\bd\[|\bcfg\[|os\.environ|getenv|input\(|\{\}|%s|\$\{)"
)

TEXTO = (".py", ".ps1", ".psm1", ".js", ".mjs", ".json", ".yaml", ".yml", ".md", ".txt",
         ".html", ".css", ".cmd", ".bat", ".vbs", ".ini", ".cfg", ".toml", ".xml")


def parece_credencial(valor):
    """Un valor con pinta de clave, no una palabra corriente.

    Hace falta porque `clave = "positive"` es la key de un diccionario, no una
    credencial: en castellano «clave» es las dos cosas. Se exige mezcla o longitud.
    Limite conocido y dicho: una contrasena debil de solo minusculas cortas se escapa.
    """
    if len(valor) >= 20:
        return True
    hay_digito = any(c.isdigit() for c in valor)
    hay_mayus = any(c.isupper() for c in valor)
    hay_simbolo = any(c in "-_./+=~!@#$%^&*" for c in valor)
    return len(valor) >= 8 and (hay_digito or hay_mayus or hay_simbolo)


def es_repo(carpeta):
    """True si `carpeta` esta dentro de un repositorio git (y git existe)."""
    try:
        r = subprocess.run(["git", "-C", carpeta, "rev-parse", "--is-inside-work-tree"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
    except OSError:
        return False
    return r.returncode == 0 and r.stdout.strip() == "true"


def versionados(carpeta):
    r = subprocess.run(["git", "-C", carpeta, "ls-files"], capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    return [x for x in (r.stdout or "").split("\n") if x.strip()]


def revisa_texto(texto):
    hallazgos = []
    for i, linea in enumerate(texto.split("\n"), 1):
        if len(linea) > 2000:
            continue
        for pat, que in PATRONES:
            m = re.search(pat, linea)
            if not m or INOCENTE.search(linea):
                continue
            # El primer patron captura el valor: se exige que tenga pinta de clave.
            if que == "asignacion de clave con valor" and not parece_credencial(m.group(2)):
                continue
            hallazgos.append((i, que, linea.strip()[:90]))
            break
    return hallazgos


def control():
    # Control POSITIVO: si el detector no ve esto, no vale para nada. Las dos claves son
    # FALSAS, escritas a mano para esta prueba, y llevan NO-ES-SECRETO en su misma linea.
    plantados = ('api_key = "sk-abc123def456ghi789jkl012"\n'    # NO-ES-SECRETO
                 'password = "TrucoDeVerdad2026!"\n')           # NO-ES-SECRETO
    hp = revisa_texto(plantados)
    print("CONTROL POSITIVO: %d de 2 claves plantadas" % len(hp))
    for n, que, _l in hp:
        print("   linea %d: %s" % (n, que))

    # Control NEGATIVO: lineas de codigo corriente que NO son credenciales.
    inocentes = (
        'clave = "positive" if ref[1] == 0 else "negative"\n'
        'self.usuario, self.clave = c["usuario"], c["clave"]\n'
        'token = os.environ.get("ALGO")\n'
    )
    hn = revisa_texto(inocentes)
    print("CONTROL NEGATIVO: %d falsos positivos sobre 3 lineas inocentes" % len(hn))
    for n, que, l in hn:
        print("   linea %d: %s -> %s" % (n, que, l))

    bien = len(hp) >= 2 and len(hn) == 0
    print("resultado:", "OK, ve claves y no se inventa ninguna" if bien else "MAL, NO VALE")
    return 0 if bien else 1


def main():
    if "--control" in sys.argv:
        return control()
    carpetas = [a for a in sys.argv[1:] if not a.startswith("--")] or [os.getcwd()]
    total = revisados = 0
    for p in carpetas:
        if not es_repo(p):
            print("NO ES UN REPOSITORIO (o falta git): %s" % p)
            continue
        revisados += 1
        nombre = os.path.basename(os.path.abspath(p))
        for rel in versionados(p):
            if not rel.lower().endswith(TEXTO):
                continue
            ruta = os.path.join(p, rel.replace("/", os.sep))
            try:
                with open(ruta, encoding="utf-8", errors="replace") as f:
                    contenido = f.read()
            except OSError:
                continue
            for n, que, _linea in revisa_texto(contenido):
                # NO se imprime la linea. Un verificador que vuelca lo que encuentra lo
                # propaga: al registro, y al contexto de un agente que lo lea.
                # Fichero:linea:tipo basta para ir a mirarlo a mano.
                print("HALLAZGO  %s/%s:%d  (%s)" % (nombre, rel, n, que))
                total += 1

    print()
    print("repositorios revisados: %d de %d" % (revisados, len(carpetas)))
    print("credenciales encontradas DENTRO de ficheros versionados: %d" % total)
    if total:
        return 1
    return 0 if revisados else 2


if __name__ == "__main__":
    sys.exit(main())
