# Catalog operations

The catalog service stores metadata. It never hosts, proxies or mirrors provider
map archives. PostgreSQL is reachable only inside the Docker network.

## Deployment

There is one path. GitHub Actions tests the exact `main` commit, publishes one
immutable image, waits for the `confirm_production_deploy` gate and sends one
request:

```text
deploy sha256:<64 lowercase hex characters> <40 lowercase hex revision>
```

The principal that sends it is deploy-only. It has no shell, status or migration
command. A root helper on the server then holds one operations lock and:

1. checks the digest, revision, target, previous state and Compose configuration;
2. pulls the image and checks its source and revision labels;
3. reads the migration list from that image and the ledger from the database;
4. refuses unless the ledger is an exact prefix of the list;
5. if migrations are pending, writes a database snapshot. A failed snapshot stops
   the deploy before any SQL;
6. runs the migrations from the same image and checks that the ledger now equals
   the list;
7. replaces the API and the scheduler, and checks health, digest and release;
8. records the state, keeps the previous image for a rollback and removes older
   images of the same repository.

When another production operation holds the lock, the helper waits up to ten
minutes and then refuses. On a failure the previous services stay or return.
Volumes and the database container are never replaced, and the schema is never
downgraded. If the result of a request is unknown, read the recorded state and the
ledger before a retry.

Do not add a migration number to the request, a migration branch, manual SQL or a
second protocol. `Tests/deployment-simplicity-contract-tests.py` checks this.

## Migrations

- Files are numbered `001`, `002` and so on without gaps. Duplicates, aliases,
  gaps, unknown ledger entries and a ledger ahead of the image are refused.
- Pending files run in order in one transaction together with their ledger entries.
  Running the command again changes nothing.
- The previous API and scheduler keep running during a migration and can return
  after a failure. Every migration must be backward-compatible with the running
  revision and with a rollback to it.
- Use expand/contract changes: additive tables, nullable or default-safe columns,
  additive indexes. Remove old schema in a later migration after nothing uses it.
- Stop for a separate review when a migration drops or renames something, changes
  the meaning of data, needs the new code first, cannot run in a transaction, needs
  downtime or needs a large external backfill.

Local check. The second run proves that the command is idempotent:

```sh
terento-catalog-migrate
terento-catalog-migrate
python backend/catalog-api/tools/check_catalog_database.py
```

## Client address and limits

The direct peer of every request is the reverse proxy. The client address comes from
`X-Forwarded-For` only when the peer is a trusted proxy: the rightmost hop that is
not a trusted proxy. A malformed hop falls back to the peer address.
`CATALOG_TRUSTED_PROXIES` lists trusted addresses or networks. The default is
loopback and the private ranges; `none` disables the header.

| Limit | Value |
| --- | --- |
| Map events | 600 per client address per minute |
| Compatibility reports | 300 per client address per minute |
| Support reports | 30 per client address per 24 hours |
| Socket read or write | 60 seconds |
| PostgreSQL connections | 20 threads per process |

One installation of 100 maps sends about 700 map events. A request counts only when
its size and content type are valid. `429` is retryable. A request that gets no
database slot fails with `503`.

The public compatibility lists are recomputed at most once a minute per process. In a
database outage the last result is served, or the request fails at once, for ten
seconds before the next attempt. `/health` does not wait for a slot.

## Map style previews

The preview renderer is the only job that downloads provider maps. It runs in
`catalog-scheduler`, takes one map at a time inside its window, draws the tiles and
deletes the download.

Required configuration:

- the asset volume mounted read-write in `catalog-scheduler` at the same
  `TERENTO_ASSET_ROOT` as in the API, and a work volume at
  `TERENTO_PREVIEW_WORK_DIR`;
- a CPU and memory limit on `catalog-scheduler`, for example `cpus: 1.0` and
  `mem_limit: 2g` on a 2 CPU, 8 GB host;
- `MAP_PREVIEW_ENABLED=true`.

Settings are listed in the [service README](../README.md#map-style-previews). For a
large first fill use `MAP_PREVIEW_WINDOW_UTC=00:00-00:00`. Each extra
`MAP_PREVIEW_RENDER_JOBS` raises the memory limit of the renderer by 512 MiB.

Behavior:

- One renderer runs at a time, with a 15-minute lease that it renews. After a
  deploy the next renderer continues within 15 minutes, removes leftovers and keeps
  every published layer.
- A layer whose every tile has one flat colour is dropped and the next candidate
  package is tried. If none draws anything, the layer is `NOT_COVERED` and is tried
  again after `MAP_PREVIEW_REFRESH_DAYS`.
- Tiles are served only for styles in the public manifest. A `PAUSED` provider with
  previews on is drawn but stays out of the manifest until it is `ACTIVE`.
- Turning previews off hides the layers at once. The next window deletes the files.
- A place taken off `contracts/map-preview-areas.json` leaves the page at once. The
  next window deletes its tiles and records. A place put back is drawn again.
- `MAP_PREVIEW_MAX_TOTAL_BYTES` (28 GB, counted in disk blocks) and
  `MAP_PREVIEW_MIN_FREE_BYTES` (35 GB) stop a window with a warning instead of filling
  the disk. The free space is for the web installer, which prepares maps of up to 4 GB
  on the same disk.

Switch providers on one at a time in Admin under Providers, Map style previews. Then
check the `map-preview-renderer` heartbeat, the provider's layer table and
`/maps/previews/manifest.json`.
