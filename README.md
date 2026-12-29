# Discord bots

Spiritual successors to [DecimBOT](https://github.com/Skavenlord58/DecimBot2) and [BasedSchizoBOT](https://github.com/Skavenlord58/BasedSchizoBOT),
this time developed as a community project in a monorepo.

- [Šimek](https://cs.wikipedia.org/wiki/Miloslav_%C5%A0imek) is the successor to BasedSchizoBOT (Šimek -> Schizo) (easy to remember by the S)
- [Grossmann](https://cs.wikipedia.org/wiki/Ji%C5%99%C3%AD_Grossmann) is the successor to DecimBOT
- [Krampol](https://cs.wikipedia.org/wiki/Ji%C5%99%C3%AD_Krampol) is the successor to [DecimAutomation](https://github.com/Skavenlord58/DecimAutomation)

## Individual bots

### [Šimek](src/šimek)

A schizo impersonation bot.

The funny one.

### [Grossmann](src/grossmann)

Spiritual successor of [DecimBOT](https://github.com/Skavenlord58/DecimBot2).

### [Krampol](src/krampol)

An automation bot for Discord.

This bot will be used to automate Šimek&Grossmann's tasks to reduce overhead in the messy script I wrote for him.

## Bot configuration and setup

See [discord setup](discord_setup.md) to see which roles are needed for everything to work. 

See [configuration doc](bot_configuration.md) for some more notes.

## Setup and Environment

We use [uv](https://docs.astral.sh/uv/) for package and Python version management.

- [uv installation](https://docs.astral.sh/uv/getting-started/installation/)
- Install dependencies
  - ```shell
    uv sync --frozen --all-groups
    ```
  this installs everything needed into the `.venv` folder

- Local run
  - šimek
    - ```shell
      uv run src/šimek/main.py
      ```
  - grossmann
    - ```shell
      uv run --group nethack src/grossmann/main.py
      ```

Grossmann’s `/nethack` commands require a curses-enabled NetHack executable and DejaVu Sans Mono.
The Docker image includes both. For local games, set `NETHACK_PATH` in `.env` if `nethack` is outside your PATH.

Make .env file following [.env.sample](.env.sample) and fill there the required variables.

## Deployment

See [development.md](development.md) for more details beyond this readme.

### Docker

Docker images are automatically built and pushed to GitHub Container Registry (GHCR) on every push to main and on version tags.

#### Pull and run a bot

```shell
# Pull the latest image
docker pull ghcr.io/itpsoft/discord-bots:latest

# Run Grossmann (default)
docker run -d --name grossmann --env-file .env -v nethack:/var/games/nethack ghcr.io/itpsoft/discord-bots:latest

# Run Šimek
docker run -d --name simek --env-file .env ghcr.io/itpsoft/discord-bots:latest python -u src/šimek/main.py

# Run Krampol
docker run -d --name krampol --env-file .env ghcr.io/itpsoft/discord-bots:latest python -u src/krampol/main.py
```

#### Build and run locally

Using Docker Compose (recommended):
```shell
# Build the image
docker compose build

# Run specific bot(s)
docker compose up grossmann  # or simek
docker compose up -d grossmann  # run in background

# Run all bots
docker compose up -d

# Stop bots
docker compose down
```

Using Docker directly:
```shell
docker build -t discord-bots .
docker run --env-file .env -v nethack:/var/games/nethack discord-bots
```

Both Compose configurations mount a dedicated volume at `/var/games/nethack`.
Save the game in NetHack before replacing the container. The volume preserves files, but a running session ends on restart.

#### Deploying to Portainer

[docker-compose.portainer.yaml](docker-compose.portainer.yaml) contains the configuration for deploying the bot to Portainer,
and it's automatically being pulled.

### Bare Metal

Currently deployed on bare metal (see historical deployment in `src/krampol/systemd files/`).

## Development

### Checks

Run linting and formatting:
```shell
uv run poe format-code
```
or if you activated the `.venv`
```shell
poe format-code
```

### Tests

run
```shell
uv run pytest
```
or if you activated the `.venv`, just
```shell
pytest
```

See [development.md](development.md) for more information.

### Adding packages

See the [documentation](https://docs.astral.sh/uv/concepts/projects/dependencies/#adding-dependencies).

- Environment locking after updating dependencies
  - ```shell
    uv lock
    ```

## Troubleshooting

See [troubleshooting.md](troubleshooting.md) for more information.