# Using `portwarden check` as a pre-flight guard

`portwarden check` is designed to be cheap and to fail loudly. It exits with
status `1` when any conflict is detected, so it composes naturally with git
hooks, Make, and CI pipelines.

## Git pre-commit hook

Catch duplicate port declarations before they land in the repo. Live socket
inspection is usually noise at commit time, so use `--static-only`:

```bash
#!/bin/sh
# .git/hooks/pre-commit
exec portwarden check --static-only --quiet
```

Make it executable with `chmod +x .git/hooks/pre-commit`.

### With the pre-commit framework

```yaml
# .pre-commit-config.yaml
repos:
  - repo: local
    hooks:
      - id: portwarden
        name: portwarden port collision check
        entry: portwarden check --static-only
        language: system
        pass_filenames: false
        files: '(docker-compose.*\.ya?ml|compose.*\.ya?ml|\.env.*|Procfile)$'
```

## Make target

Guard `make up` so the stack never starts into a collision:

```make
.PHONY: preflight up

preflight:
	portwarden check --ignore-self

up: preflight
	docker compose up -d
```

`--ignore-self` prevents false positives when part of the stack is already
running and holding its own ports.

To resolve conflicts automatically instead of failing:

```make
up:
	portwarden check --ignore-self --quiet || portwarden remap
	docker compose up -d
```

Docker Compose picks up `docker-compose.override.yml` automatically, so the
remapped ports take effect without any extra flags. Add the override file to
`.gitignore` if remaps are machine-specific.

## CI

On CI runners nothing else is listening, so live checks add little. Static
mode still catches the common mistake of two services claiming the same host
port:

```yaml
# GitHub Actions
- name: Port collision check
  run: |
    pip install portwarden
    portwarden check --static-only
```

## Machine-readable output

All of the above accept `--json`, which emits a list of conflict objects on
stdout. This is useful if you want a hook to post annotations or a custom
summary:

```bash
portwarden check --json | jq '.[] | "\(.port)/\(.protocol): \(.reason)"'
```
