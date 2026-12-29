# claude-code-guardrails

Hooks for Claude Code that stop a few
failure modes of coding agents: editing a file without having read it, rewriting
protected instruction files, running Python inside a downloaded folder, repeating
known mistakes in shell commands, and leaving the session waiting for a permission
dialog that nobody will answer.

Each hook is a small Python script that uses only the standard library. Each one has
tests with positive controls (the failure, written on purpose, must be caught) and
negative controls (normal work must pass).

Code comments, docstrings and the messages that the hooks send to the model are in
Spanish.

## What is included

| File | Event | What it does |
|---|---|---|
| `lee_entero.py` | PreToolUse: Write, Edit, MultiEdit | Denies an edit to a code or Markdown file that the agent has not read in this session, has read only in part, or read before somebody else changed it. In a large file it accepts the "neighborhood" of the edit instead of the whole file (see `vecindad.py`). |
| `apunta_escritura.py` | PostToolUse: Write, Edit, MultiEdit | Records the sha256 of each file that the session writes, so `lee_entero.py` does not invalidate a read because of the session's own edits. |
| `vecindad.py` | module | Computes what must be read around an edit: the enclosing AST node and its users in Python, the function in PowerShell (native parser), the function or class in JS/TS/JSX, the section in Markdown. When it cannot compute it, it returns nothing and the whole file is required. |
| `protege_memoria.py` | PreToolUse: Write/Edit and Bash/PowerShell | Protects files and folders (by default the project's `CLAUDE.md` and `CLAUDE.local.md`). `Write` over an existing protected file is always denied. Any other change needs a temporary permission that a person opens with `abre_permiso.py`. Shell commands whose write target is protected are denied too, also through `.py` or `.ps1` scripts that they launch. |
| `abre_permiso.py` | run by a person | Opens the permission for `PROTEGE_MINUTOS` minutes, or closes it with `--cierra`. |
| `avisa_sombra_python.py` | PreToolUse: Bash/PowerShell | Warns, and never blocks, when Python is about to start without `-P` or `-I` in a directory that contains a file with the name of a standard library module (`struct.py`, `sitecustomize.py`...). That file would run on import. |
| `repetidos.py` | PreToolUse: Write/Edit and Bash/PowerShell | Denies nine known mistakes, each with a fixed number and a suggested fix: a long job launched over ssh, killing processes by name, BOM in JSON written by Windows PowerShell, a scheduled task that opens a console, ssh to a LAN address, and others. A comment `permitido:<number> reason` allows one case. |
| `sin_marca_commit.py` | PreToolUse: Bash/PowerShell | Denies `git commit` when the message carries a `Co-Authored-By: Claude` or `Anthropic` line. For repositories where you do not want that line. |
| `limita_agentes.py` | PreToolUse: Agent, Task | A subagent cannot launch helpers (one `Explore` reviewer at most). The main session gets a reminder when 5 or more agents worked in the last 10 minutes. |
| `apunta_fallos.py` | PostToolUseFailure | Logs each failed tool call: tool, target and a short error, with credentials masked. Never blocks. |
| `avisa_config.py` | ConfigChange | Logs a settings change in the middle of a session and tells the model. Credential values are never written. |
| `sin_nadie_delante.py` | PermissionRequest | When a subagent asks for permission, or nobody has touched the keyboard or the mouse for 2 minutes, it answers "no" with instructions, so the session does not wait for hours. It never answers "yes". |
| `verifica_claves.py` | run by hand | Looks for credentials in the files that git tracks in one or more repositories. It prints file, line and type, never the line itself. |
| `shells.py`, `rutas.py` | modules | The list of shell tools (`Bash`, `PowerShell`) and the paths of the state folder. |

Tests: the `prueba_*.py` files, the `--prueba` or `--control` mode of several hooks,
and `pruebas.py`, which runs all of them.

## Why

Instructions in `CLAUDE.md` depend on the agent remembering them, and that is exactly
what fails when the agent is deep in a task. A hook runs outside the agent. Two details
decide whether a hook works:

- With `bypassPermissions`, a `PreToolUse` hook that returns
  `permissionDecision: "ask"` stops nothing: the harness grants the permission and no
  dialog appears. Only `deny` stops. These hooks use `deny` where they must stop and
  `additionalContext` where they only warn.
- On Windows, `sys.stdin` decodes with the console code page, not with UTF-8. A hook
  that does `json.loads(sys.stdin.read())` receives accented characters broken, and it
  fails without an error: it just matches less. Every hook here reads
  `sys.stdin.buffer` and decodes UTF-8, and `prueba_entrada_utf8.py` fails if one stops
  doing it.

## Requirements

- Python 3.11 or later, standard library only: the example settings call `python -P`,
  which first appeared in Python 3.11. Only Python 3.12 was tested.
- A Claude Code version with hooks. The events `PostToolUseFailure`, `ConfigChange`
  and `PermissionRequest` exist in the version that these hooks were used with; check
  that yours has them.
- `git`, for `verifica_claves.py`.
- Some parts need Windows: the idle time of `sin_nadie_delante.py`, and the PowerShell
  cases of `vecindad.py`, which need `powershell` or `pwsh` in the PATH. The rest is
  plain Python, but it was tested only on Windows 11.

## Installation

1. Copy this folder to a stable place, for example `~/.claude/guardrails-hooks/`.
2. Merge the blocks that you want from `settings.example.json` into
   `.claude/settings.json` (project) or `~/.claude/settings.json` (user). Replace
   `/path/to/claude-code-guardrails` with the real path. Forward slashes also work on
   Windows.
3. Keep `python -P` (or `-I`) in the commands. It keeps the current directory out of
   `sys.path`, so a file planted in the project cannot replace a module of the hook.
4. Keep `"PYTHONIOENCODING": "utf-8"` in the `env` block.
5. Run the tests (below) before you rely on the hooks.

The hooks are independent, with these exceptions: `lee_entero.py` needs
`apunta_escritura.py` (PostToolUse) and `vecindad.py`; `abre_permiso.py` belongs to
`protege_memoria.py`; most hooks import `rutas.py` and `shells.py`.

## Configuration

Everything is optional. Environment variables can go in the `env` block of
`settings.json`. Lists use `os.pathsep` as separator: `;` on Windows, `:` elsewhere.

| Variable | Default | Used by |
|---|---|---|
| `GUARDRAILS_ESTADO` | `~/.claude/guardrails` | state and logs of all hooks |
| `LEE_ENTERO_RAICES` | the project folder (`CLAUDE_PROJECT_DIR`, or the `cwd` of the event) | folders where `lee_entero.py` acts |
| `PROTEGE_RUTAS` | `CLAUDE.md` and `CLAUDE.local.md` of the project | protected files and folders |
| `PROTEGE_PERMISO` | `<state>/permiso-memoria.txt` | the permission file |
| `PROTEGE_MINUTOS` | `15` | how long the permission lasts |
| `PROTEGE_LOG` | `<state>/memoria-cambios.log` | allowed and denied changes |
| `REPETIDOS_REGISTRO` | `<state>/repetidos.jsonl` | log of `repetidos.py` |
| `APUNTA_FALLOS_REGISTRO` | `<state>/fallos-herramienta.jsonl` | log of failed tool calls |
| `LIMITA_CASA` | `<state>/agentes` | per-agent counters of `limita_agentes.py` |
| `LIMITA_TOPE` | `5` | agents at once before the reminder |
| `SIN_NADIE_SEGUNDOS` | `120` | idle seconds before `sin_nadie_delante.py` answers "no" |

## Usage

Once installed, the hooks act by themselves. These commands are for a person:

```
python abre_permiso.py                     # allow changes to protected files for 15 minutes
python abre_permiso.py --cierra            # close the permission now
python verifica_claves.py REPO [REPO...]   # credentials in tracked files
python apunta_fallos.py --resumen          # last failed tool calls
python avisa_config.py --historico         # last configuration changes
python limita_agentes.py --deja AGENT N    # let that subagent launch N more
```

Inside Claude Code, put `!` in front to run one from the prompt.

Two modes measure a hook against your own history instead of hand-written cases:

```
python -I prueba_protege_memoria.py --corpus   # how many of your real commands it would deny
python -I avisa_sombra_python.py --corpus      # how many it would warn about
```

They read `~/.claude/projects/*/*.jsonl` (or the pattern that you pass) and print some
of the matching commands on screen. They send nothing anywhere.

## Tests

```
python -I pruebas.py --dos
```

This runs the 15 test benches twice in a row: a test that carries state from one run
to the next passes the first time and fails the second. Each bench works in temporary
folders and removes them. On Windows 11 with Python 3.12: 15 of 15 benches pass, in
both rounds.

## Limits

- `lee_entero.py` checks that the file was read, not that it was understood. It does
  not see the same feature added under another name in another file. Outside its root
  folders it does nothing, and if it cannot read the transcript it lets the edit pass.
- `vecindad.py` is exact for Python (AST) and PowerShell (native parser). For JS and TS
  it is approximate (regular expressions and brace count), and a block whose braces do
  not close is discarded.
- `protege_memoria.py` does not stop the agent from writing the permission file with a
  shell command; it adds an explicit step and a log. A protected file also matches by
  its name alone, so `echo x > other/CLAUDE.md` is denied too. Paths built from
  variables or pieces are not seen. Programs outside Claude Code are not covered.
- `avisa_sombra_python.py` covers the `sys.path` link of the attack, not the download
  or other payloads. It warns and never blocks.
- `repetidos.py` knows only its nine forms. A `.py` file written with Write is not
  inspected. If a control fails internally, it lets the command pass.
- `sin_nadie_delante.py` measures idle time only on Windows. Elsewhere it answers only
  for subagents.
- The fields that `apunta_fallos.py`, `avisa_config.py` and `sin_nadie_delante.py` read
  from their events come from the Claude Code version they were used with. If yours
  sends other field names, the logs have less detail; the hooks still do not block.
- Tested on one Windows 11 machine only.

## En español

Hooks para Claude Code que frenan errores típicos de un agente de código. Cada hook es
un script de Python sin dependencias externas, con sus pruebas.

- `lee_entero.py` no deja editar un fichero que el agente no ha leído entero.
  `apunta_escritura.py` y `vecindad.py` trabajan con él.
- `protege_memoria.py` protege ficheros de instrucciones. El permiso lo abre una
  persona con `abre_permiso.py`.
- `avisa_sombra_python.py` avisa si un módulo plantado va a ganar un import de Python.
- `repetidos.py` para nueve errores conocidos en órdenes de shell.
- `sin_marca_commit.py`, `limita_agentes.py`, `apunta_fallos.py`, `avisa_config.py` y
  `sin_nadie_delante.py` cubren commits, subagentes, fallos, cambios de configuración y
  permisos sin nadie delante.
- `verifica_claves.py` busca credenciales en los ficheros que versiona git.

Instalación: copia la carpeta y pasa los bloques de `settings.example.json` a tu
`settings.json`, con la ruta real. Pruebas: `python -I pruebas.py --dos`. Las variables
de configuración y los límites están en las secciones de arriba. Los comentarios y los
mensajes de los hooks están en español.
