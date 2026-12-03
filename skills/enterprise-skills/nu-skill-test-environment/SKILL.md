---
name: nu-skill-test-environment
description: How to start a product's build on the local machine for testing: where to find the run command, how to wait for it, and how to leave nothing behind. Used at Stage 11.
---

# nu-skill-test-environment

## Applies to
Auto-loads for `nu-environment-engineer`. Use it whenever a specialist needs a running build to test.

## Method
1. Find the project's own run command. Look in this order and take the first that exists:
   - the README or a `docs/` page that says how to run the product locally,
   - a compose file (`compose.yaml`, `docker-compose.yml`): `docker compose up`,
   - a `Makefile` target such as `run`, `serve` or `dev`,
   - the manifest's scripts (`start` or `dev` in `package.json`, a script entry in `pyproject.toml`),
   - a `Procfile`.
   With none, stop: report `not-run` with `no run command`. Do not write one.
2. Read how the build is configured. A product that follows the Twelve-Factor App reads its config from the environment (factor III) and binds its own port (factor VII). Use the project's example file (`.env.example`) for values. A missing secret is reported, never invented and never taken from production.
3. Prefer the build closest to what ships (Twelve-Factor factor X, dev/prod parity): the production build served locally before a hot-reload dev server, when the project has both.
4. Use only local, disposable backing services: a local or containerised database, seeded from the project's own fixtures or seed script. Never a shared or production database.
5. Check the port is free before starting (`lsof -i :<port>`). Change the port only through the project's own setting.
6. Start the build in the background, bound to `127.0.0.1`. Send its output to a log file outside the repo. Record the process id.
7. Wait for readiness with a bound: ask the health endpoint, or the root page, every few seconds for a fixed time (for example 60 seconds). Ready means an HTTP answer below 500. No answer in time is a failure; read the log.
8. Hand over: the address, the run command and the file it came from, what answered the health check, and the stop command.
9. Stop the build when the checks are done: stop the process by its id, or `docker compose down`. Check the port is free again.

## Checklist
- [ ] The run command came from a project file, and the file is named.
- [ ] The build is bound to the local machine.
- [ ] No production secret, data or service is used.
- [ ] The health check answered within the bound.
- [ ] The log is outside the repo and the working tree is clean (`git status --porcelain`).
- [ ] The stop command is in the reply.

## Output
In the reply:

```
result: done | not-run
address: http://127.0.0.1:<port>
run command: <command>, from <file>
health: GET <path> answered <code> after <seconds>s
stop: <command>
blocked: <empty, or no run command, or what is missing>
```

## Do not
- Do not invent a run command or add one to the repo.
- Do not bind to `0.0.0.0` or expose the build through a tunnel.
- Do not point the build at production or at a shared environment.
- Do not report an address that did not answer the health check.
- Do not let a check that needs the build count as passed when the build did not start. It is `not-run`.
- Do not leave a process, a container or a file behind.
