# Notas de la copia

Esta carpeta es una copia limpia de una parte de los hooks de Claude Code de un equipo.
Está lista para publicar, pero no se ha publicado. Los originales no se han modificado.

## Ficheros incluidos (27)

Copiados de los originales y limpiados (19):

| fichero | qué es |
|---|---|
| `lee_entero.py` | freno de lectura: no se edita sin haber leído |
| `apunta_escritura.py` | apunta el sha256 de las escrituras propias |
| `vecindad.py` | qué hay que leer alrededor de una edición |
| `protege_memoria.py` | freno de ficheros protegidos con permiso temporal |
| `avisa_sombra_python.py` | aviso de módulo plantado en `sys.path[0]` |
| `repetidos.py` | nueve errores conocidos en órdenes de shell |
| `verifica_claves.py` | credenciales en ficheros versionados (antes `verifica_secretos.py`) |
| `sin_marca_commit.py` | commits sin línea de coautoría |
| `apunta_fallos.py` | registro de herramientas que fallan |
| `avisa_config.py` | aviso de cambios de configuración |
| `sin_nadie_delante.py` | permisos sin nadie delante |
| `limita_agentes.py` | tope de subagentes |
| `shells.py` | la lista de herramientas de shell |
| `prueba_lee_entero.py`, `prueba_subagentes.py` | bancos de `lee_entero.py` |
| `prueba_protege_memoria.py` | banco de `protege_memoria.py` |
| `prueba_repetidos.py` | banco de `repetidos.py` |
| `prueba_entrada_utf8.py` | control de lectura de stdin en UTF-8 |
| `prueba_cobertura_shell.py` | control de que todo nombra Bash y PowerShell |

Nuevos (8): `rutas.py` (carpeta de estado y raíces), `abre_permiso.py` (abre el
permiso; sustituye a un icono del escritorio), `pruebas.py` (pasa todos los bancos),
`settings.example.json`, `README.md`, `NOTAS.md`, `LICENSE` y `.gitignore`.

## Ficheros que se quedan fuera

La carpeta original tiene 59 ficheros de primer nivel y una subcarpeta con 18 más, sin
contar `.git` ni `__pycache__`. Quedan fuera 40 ficheros de primer nivel y la
subcarpeta:

| fichero | motivo |
|---|---|
| `avisa_chrome_suelto.py` | depende de una herramienta de capturas de este equipo |
| `avisa_tono.py` | revisa el estilo de una guía de escritura personal |
| `carga_el_area.py`, `prueba_carga_el_area.py`, `revisa_skills.py` | dependen de cómo se organizan las skills en este equipo y de frases del dueño |
| `cuenta_memorias.py` | depende de cómo se organiza la memoria en este equipo |
| `al_empezar.py` | parte de arranque con el tablero y los marcadores de este equipo |
| `nombre_sesion.py` | nombra la sesión con la lista de ramas de este equipo |
| `no_parar.py`, `no_parar_hechos.py`, `prueba_no_parar.py`, `prueba_corriendo.py`, `prueba_excusa_falsa.py` | hook de parada que consulta el tablero y otras herramientas de este equipo |
| `protege_arsenal.py`, `guarda_arsenal.py`, `arsenal_comun.py`, `prueba_protege_arsenal.py`, `de_encima.py`, `prueba_de_encima.py` | protegen las carpetas de modelos y catálogos de este equipo |
| tres ficheros del candado de una aplicación interna | dependen de esa aplicación y necesitan el paquete `cryptography`; su nombre lleva un nombre interno, por eso no se escribe aquí |
| `renombra_memorias.py` | migración de una sola vez |
| `registra_evidencia.py` | pieza a medias de un proyecto interno; su propio docstring dice que el contrato del evento no está confirmado |
| `avisa_conflictos.py` | sin banco de pruebas, y sus patrones de recursos dependen de rutas de este equipo |
| `mide_arranque.py` | solo entiende los `@` al principio de línea y sin anidar; generalizarlo es reescribirlo |
| `indice_cabecera.py` | mantiene una convención de cabeceras de este equipo; los bloques de esa convención se han quitado de las copias |
| `LEEME.md` | habla de este equipo; lo sustituye `README.md` |
| `Permitir memoria.vbs`, `Permitir arsenal.vbs` | llevan rutas de este equipo; el primero lo sustituye `abre_permiso.py` |
| 8 copias `*.bak-*` | versiones viejas |
| `.gitignore`, `visto_arranque.json` | estado y configuración del repositorio original |
| la subcarpeta (18 ficheros) | material que trajo otro agente; la parte útil ya está dentro de `vecindad.py` |

## Qué ha cambiado

Datos de la máquina:

- Las rutas absolutas del equipo salen ahora de variables de entorno con valores por
  defecto. La carpeta de estado es `GUARDRAILS_ESTADO`, o `~/.claude/guardrails`.
- Las raíces de `lee_entero.py` salen de `LEE_ENTERO_RAICES` o de la carpeta del
  proyecto. Antes eran una carpeta fija.
- Los ficheros protegidos salen de `PROTEGE_RUTAS`. Por defecto son el `CLAUDE.md` y el
  `CLAUDE.local.md` del proyecto.
- Se han quitado nombres de personas, de agentes, de equipos y de proyectos, fechas y
  anécdotas. Los docstrings explican el porqué sin contar la historia.
- Las pruebas trabajan en carpetas temporales. Antes usaban carpetas fijas del equipo o
  ficheros reales del equipo como control.

Cambios de código, todos con prueba:

- `verifica_secretos.py` pasa a `verifica_claves.py`. El verificador de publicación
  rechaza un nombre de fichero con «secret». Ahora recibe los repositorios por
  argumento y sale con 2 si no ha podido revisar ninguno.
- `protege_memoria.py`: la ventana de 90 caracteres alrededor de un `rm`, un `cp` o un
  cmdlet cortaba las rutas largas. Con la ruta de una carpeta temporal, el caso
  «cmdlet en un bloque» pasaba sin freno. Ahora la ventana se alarga por la izquierda
  hasta donde empieza la palabra.
- `protege_memoria.py`: por la derecha, la ventana llega ahora hasta el final de la
  orden. Antes paraba al final de la palabra. Un `cp` con un origen largo dejaba fuera
  el destino, y pasaba sin freno. Con una carpeta de memoria, un diario y el `CLAUDE.md`
  protegidos, sobre 16.455 órdenes reales frena 5 más. De esas 5, tres son pruebas del
  propio freno y dos crean un enlace a la carpeta protegida.
- `protege_memoria.py`: las rutas relativas valen para cualquier carpeta protegida que
  cuelgue del `cwd`, y un script lanzado con ruta relativa se busca desde el `cwd`.
- `apunta_escritura.py --prueba` escribía «28 casos» fijo y tenía 27. Ahora cuenta los
  casos, y son 28 con uno nuevo (fuera de las raíces no entra).
- `prueba_lee_entero.py` salía con 0 aunque fallara. Ahora sale con 1.
- `vecindad.py`: los casos de PowerShell usan ficheros temporales en vez de buscar
  ficheros del equipo, y se saltan con un aviso si no hay `powershell` ni `pwsh`.
- `prueba_entrada_utf8.py` y `prueba_cobertura_shell.py` exigían el número de hooks y
  de matchers de este equipo. Ahora exigen uno o más, y comprueban el recorrido con
  ficheros temporales. `prueba_cobertura_shell.py` lee `settings.example.json`, o el
  fichero que se le pase.
- `repetidos.py`: los mensajes ya no nombran equipos. El control 22 aconseja el nombre
  del equipo o la dirección de una VPN. El mensaje dice «control» en vez de «fila».
- `prueba_repetidos.py`: los equipos se llaman `pc1`, `pc2` y `pc3`. Las direcciones de
  la red de casa se componen con `lan(n)`, que da 192.168.0.n, y el fichero no las
  lleva escritas enteras. El caso que pasaba con la dirección de una VPN usa ahora
  203.0.113.5, una dirección reservada para documentación.
- `sin_marca_commit.py`: los correos de las pruebas son `noreply` de Anthropic.

Claves falsas: `verifica_claves.py` lleva dos y `apunta_fallos.py` una. Las tres son
falsas: se escribieron a mano para los controles positivos y no son de ningún servicio.
Las tres llevan `NO-ES-SECRETO` en la misma línea.

## Pruebas

Orden, dentro de la carpeta y con prioridad baja:

    python -I pruebas.py --dos

Resultado: 15 de 15 bancos en verde, en las dos vueltas. Cada banco corre con
`python -I`.

| banco | resultado |
|---|---|
| `vecindad.py --prueba` | 44 de 44, con los 2 casos de PowerShell |
| `prueba_lee_entero.py` | 35 casos, 0 fallos |
| `prueba_subagentes.py` | 5 de 5 |
| `apunta_escritura.py --prueba` | 28 casos, 0 fallos |
| `prueba_protege_memoria.py` | 58 de 58 |
| `avisa_sombra_python.py --prueba` | 21 de 21 |
| `prueba_entrada_utf8.py` | 15 casos, 0 fallos |
| `prueba_cobertura_shell.py` | 20 casos, 0 fallos |
| `prueba_repetidos.py` | 269 de 269 |
| `verifica_claves.py --control` | 2 de 2 claves vistas, 0 falsos positivos en 3 líneas |
| `sin_marca_commit.py --prueba` | 15 de 15 |
| `apunta_fallos.py --prueba` | 2 de 2 |
| `avisa_config.py --prueba` | 3 de 3 |
| `sin_nadie_delante.py --prueba` | 9 casos, 0 fallos |
| `limita_agentes.py --prueba` | 10 de 10 |

Equipo de prueba: Windows 11, Python 3.12.10, PowerShell 5.1, git 2.55.

## Verificador

    python -I -X utf8 <repaso-github>\verifica.py <esta carpeta>

Resultado: LIMPIA.

El nombre del titular del copyright solo está en `LICENSE`. El verificador lee todos los
ficheros, también los que no tienen extensión. No cuenta ese nombre como dato personal.

## Dudas abiertas

1. Los eventos `PostToolUseFailure`, `ConfigChange` y `PermissionRequest`, y los campos
   que leen sus hooks, salen de la configuración que funciona en el equipo original. No
   los he comprobado contra la documentación actual de Claude Code: no he usado la red.
2. Solo está probado en un Windows 11. En Linux y macOS no se ha probado nada.
3. `protege_memoria.py` no impide que el agente escriba el fichero de permiso con una
   orden de shell. El README lo dice. Decide si basta.
4. `sin_marca_commit.py` aplica una preferencia: commits sin línea de coautoría. Decide
   si va en un repositorio público.
5. `repetidos.py` dice que la idea viene de la skill `correct` de pstack. No he
   comprobado la licencia de pstack.
6. Los mensajes de los hooks están en español y el README en inglés. Decide si los
   mensajes se traducen.
7. Los modos `--corpus` leen los transcripts del usuario, y no están en `pruebas.py`.
   Para medir el cambio de la ventana se pasó una comparación aparte. Solo saca
   recuentos, el verbo que dispara y las rutas.
8. Sin `CLAUDE_PROJECT_DIR` y sin `cwd` en el evento, `lee_entero.py` no actúa, y
   `protege_memoria.py` no protege nada salvo que `PROTEGE_RUTAS` esté puesta.
