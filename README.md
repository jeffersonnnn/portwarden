# portwarden

Detects and resolves local port collisions across docker-compose files, dev servers, and running processes before they break your stack

## Installation

```bash
pip install -r requirements.txt
```

## Usage

```bash
python main.py
```

## Features

- Static scanning of docker-compose, .env, and Procfile definitions to extract declared host ports
- Live socket inspection via psutil to map occupied ports to owning processes and containers
- Pre-flight 'check' command usable as a git hook or make target that fails fast on collisions
- Auto-remap mode that rewrites conflicting ports to free ranges and writes a compose override file
- Persistent per-machine registry reserving port ranges per project to prevent future clashes
