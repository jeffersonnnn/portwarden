# Port registry

The registry is a small per-machine store that reserves port ranges for each
project. Once a project owns a range, `check` and `remap` treat ports in that
range as belonging to it, and other projects are steered away from it.

## Location

By default the registry lives at:

- Linux: `$XDG_DATA_HOME/portwarden/registry.json`
  (falls back to `~/.local/share/portwarden/registry.json`)
- macOS: `~/Library/Application Support/portwarden/registry.json`
- Windows: `%APPDATA%\portwarden\registry.json`

Override it with `PORTWARDEN_REGISTRY=/path/to/registry.json`.

Writes are atomic (temporary file + rename) so concurrent invocations from
git hooks or `make` targets cannot corrupt the file.

## Projects

A project is identified by the absolute path of its root directory, i.e. the
directory containing the compose file that was scanned. An optional
human-friendly name can be attached when reserving.

## Commands

```console
$ portwarden registry reserve 18000-18099 --name billing
reserved 18000-18099 for billing (/home/me/src/billing)

$ portwarden registry list
project   range        path
billing   18000-18099  /home/me/src/billing
webshop   18100-18199  /home/me/src/webshop

$ portwarden registry release
released 18000-18099 for billing

$ portwarden registry prune
removed 1 entry whose project directory no longer exists
```

`reserve` without an explicit range picks the next free block of
`--size` ports (default `100`) starting at `registry.base_port` from settings.

## Rules

- Ranges are inclusive on both ends and must lie between `1024` and `65535`.
- Ranges belonging to different projects may not overlap; `reserve` fails
  with a clear message naming the owner of the overlapping range.
- A project may hold several ranges. Reserving again extends, never replaces,
  existing ranges.
- The registry only records intent. It does not bind sockets, so a reserved
  port can still be taken by an unrelated process; `check` reports that as a
  conflict like any other.

## Interaction with check and remap

- `portwarden check` warns when a project declares host ports inside a range
  reserved by a *different* project, even if nothing is currently listening.
  This catches clashes before both stacks are started at the same time.
- `portwarden remap` allocates from the current project's reserved ranges
  first. With `--reserve`, ports it picks outside any range are recorded so the
  next run is stable.

## File format

The file is plain JSON and safe to inspect, but prefer the CLI for changes:

```json
{
  "version": 1,
  "projects": {
    "/home/me/src/billing": {
      "name": "billing",
      "ranges": [[18000, 18099]]
    }
  }
}
```

Unknown keys are preserved on write so newer versions of portwarden can add
fields without older versions discarding them.
