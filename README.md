# portwarden

Detects and resolves local port collisions across docker-compose files, dev
servers, and running processes *before* they break your stack.

If you have ever run `docker compose up` only to see
`Bind for 0.0.0.0:5432 failed: port is already allocated`, portwarden is for
you. It reads the ports your project *declares*, compares them with the ports
your machine is *actually using*, and tells you exactly who is in the way.

## Features

- **Static scanning** of `docker-compose*.yml`, `.env` and `Procfile`
  definitions to extract declared host ports.
- **Live socket inspection** via `psutil` to map occupied ports to the owning
  process (and, when Docker is available, the owning container).
- **Pre-flight `check` command** that exits non-zero on collisions, suitable
  for git hooks, Make targets and CI.
- **Auto-remap mode** that moves conflicting host ports into free ranges and
  writes a `docker-compose.override.yml` instead of touching your originals.
- **Persistent per-machine registry** that reserves port ranges per project so
  two repos on the same laptop stop fighting over `3000`.

## Installation

```bash
pip install portwarden
```

portwarden requires Python 3.9+. Container attribution is optional and only
active when the `docker` CLI is on your `PATH`.

## Quickstart

```bash
cd my-project
portwarden scan      # list declared ports and where they came from
portwarden check     # fail fast if any declared port is taken
portwarden remap     # write an override that resolves the conflicts
```

## Commands

### `portwarden scan [PATH]`

Discovers compose files, env files and Procfiles under `PATH` (default: the
current directory) and prints every declared host port with its source:

```text
PORT   PROTO  SOURCE                         SERVICE
5432   tcp    docker-compose.yml:12          db
6379   tcp    docker-compose.yml:21          cache
3000   tcp    .env:4 (WEB_PORT)              -
8000   tcp    Procfile:1                     web
```

Port specs such as `127.0.0.1:8080:80`, `8000-8005:8000-8005` and
`9000/udp` are all understood. Container-only ports (e.g. `"80"` with no host
side) are ignored because they cannot collide on the host.

Use `--json` to get machine-readable output.

### `portwarden check [PATH]`

Runs a scan, inspects live sockets, consults the registry and reports any
collisions:

```text
CONFLICT 5432/tcp  declared by db (docker-compose.yml:12)
                   held by postgres (pid 4121)
CONFLICT 3000/tcp  declared twice: .env:4 and Procfile:2
```

Exit codes:

| Code | Meaning                                  |
|------|------------------------------------------|
| 0    | No conflicts                             |
| 1    | One or more conflicts found              |
| 2    | Usage or configuration error             |

Useful flags:

- `--ignore-self` – do not count sockets owned by this project's own running
  containers (handy when the stack is already up).
- `--static-only` – skip live socket inspection; only report duplicate
  declarations.
- `--quiet` – print nothing on success.

See [docs/hooks.md](docs/hooks.md) for wiring `check` into git and Make.

### `portwarden remap [PATH]`

Computes a remap plan for every conflicting compose port and writes it to
`docker-compose.override.yml` (or the file given by `--output`). Your
original compose files are never modified.

```bash
portwarden remap --dry-run      # show the plan without writing
portwarden remap --range 20000-20999
```

Replacement ports are taken from the project's registry reservation when one
exists, otherwise from `--range` (default `20000-29999`). Ports that are in
use, declared elsewhere in the project, or reserved by another project are
skipped.

> Ports declared only in `.env` or a `Procfile` are reported in the plan but
> not rewritten automatically; update those values by hand.

### `portwarden registry`

Manages the per-machine reservation file.

```bash
portwarden registry reserve myapp 21000-21099
portwarden registry list
portwarden registry release myapp
```

Reservations are exclusive: overlapping ranges are rejected. The registry
lives at:

- Linux: `$XDG_DATA_HOME/portwarden/registry.json`
  (falls back to `~/.local/share/portwarden/registry.json`)
- macOS: `~/Library/Application Support/portwarden/registry.json`
- Windows: `%APPDATA%\portwarden\registry.json`

Override the location with the `PORTWARDEN_REGISTRY` environment variable.

## Configuration

portwarden reads an optional `[tool.portwarden]` table from your project's
`pyproject.toml`:

```toml
[tool.portwarden]
project = "myapp"                  # registry name; defaults to directory name
compose_files = ["docker-compose.yml", "compose.dev.yml"]
env_files = [".env", ".env.local"]
env_port_suffixes = ["_PORT"]
ignore_ports = [22]
remap_range = "20000-29999"
```

All keys are optional; sensible discovery defaults apply when omitted.

## Development

```bash
pip install -e ".[dev]"
pytest
```

## License

MIT
