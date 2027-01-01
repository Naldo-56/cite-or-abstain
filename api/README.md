# Local assistant

A page on your own computer that answers a question by quoting the official sheets, or says
it cannot. It needs only Docker: Docker Engine with Compose on Linux, Docker Desktop on
Windows. Run the commands from the root of the repository.

## Start

    docker compose --profile app up -d
    docker compose --profile app logs -f setup model

Then open <http://127.0.0.1:8000>. The page answers once `docker compose --profile app ps`
shows `api` as healthy.

The first start downloads the images, the answering model, the embedding model and the
sheets, then builds the index. **Building the index takes hours without a strong processor**
(see below). It can be stopped at any time: the next start resumes where it was. Later starts
skip all of this.

After updating the code, add `--build`: Compose does not rebuild the image by itself.

With an NVIDIA card (and, on Linux, the NVIDIA Container Toolkit), the answering model runs
on it. The index is still built on the processor.

    docker compose -f docker-compose.yml -f docker-compose.gpu.yml --profile app up -d

## Stop

    docker compose --profile app down

This keeps everything downloaded and built. `down -v` deletes it all, **including the
database of the `db` service**, which `docker compose up` alone also uses.

## Needs

- Disk: about 22 GB. Answering service image 8.7 GB (3.5 GB to download), answering model
  6 GB, application image 2.4 GB, embedding model 2.3 GB, database image 0.7 GB, sheets and
  index under 1 GB.
- Memory: plan on about 12 GB for Docker with the models of this Compose file (an estimate:
  building the index took 2.9 GB, the answering model comes on top of the service once it
  answers). Without a graphics card, everything is in that memory. Docker Desktop on Windows gives its machine half of the
  computer's memory by default: raise it in `.wslconfig` if needed.
- Time to build the index: about 7 hours for 21,701 passages, estimated from 320 of them
  (0.86 a second) on a 16-thread processor that was also busy with other work.
- Without a graphics card, one answer can take several minutes. The service waits 10 minutes.

## Settings

Optional, in `.env` at the root (see `.env.example`).

| Setting | Use |
|---|---|
| `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` | An OpenAI-compatible service that already runs. No model is pulled then, but the `ollama` container still starts, idle. |
| `APP_DATABASE_URL` | Keep the index in another database (PostgreSQL with pgvector and unaccent). |
| `APP_PORT` | Port of the page (8000). |

Inside a container, `127.0.0.1` is the container: use `host.docker.internal` for a service on
your computer. On Linux, that service must also listen on the Docker network, not only on
`127.0.0.1`. A `.env` written to run the code outside Docker may hold such an address in
`LLM_BASE_URL`.

Another `LLM_MODEL` or service gives answers that were never measured.

## What it does and does not do

- The search and threshold settings are those of the measured run of cite-or-abstain
  (`runs/2027-01-01-cite-or-abstain-2`). The measured sheets are **not** necessarily yours:
  the download address always gives today's sheets. Each reply shows the date of the sheets
  used. The index is not updated by itself; to take newer sheets, delete its volumes.
- The scores of that run are provisional: no person has reviewed the answers yet.
- An index that already exists is never replaced. One built by another embedding model stops
  the setup with a message.
- One question at a time: another one gets "busy".
- Questions are not stored or logged by this service. With another answering service, the
  question is sent to it, and that service has its own rules.
- The page is reachable from this computer only (`127.0.0.1` or `localhost`). There is no
  login: do not publish it on a network.
- This tool informs. It does not replace legal advice or the official site.

## API

`POST /api/questions` with `{"question": "..."}` (JSON, 1 to 500 characters) returns `kind`
(`answer`, `abstention` or `error`), `reason`, `message`, `statements`, `closest_sheets`,
`source` and `disclaimer`. An `error` is a technical failure and says nothing about what the
sheets hold. `GET /api/health` answers 200 once questions can be processed, 503 before. It
does not call the answering service.

Without Docker: `uv run --group local python -m api`, with the variables of `.env.example`
and an index built by `python -m pipeline.index`.
