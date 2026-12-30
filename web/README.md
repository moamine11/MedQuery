# Dalil: clinical protocol assistant (web app)

Web interface for Project 8, in English, French and Arabic (right-to-left).
It has four screens: assistant chat, medical library, document viewer and dosage calculators.

**This is a demo.** Answers come from keyword matching over 9 synthetic documents in `mock/`.
It is not connected to the MedQuery database or NLP pipeline yet. Do not use it for clinical decisions.

## Run

Needs Node 20 or later. There are no packages to install.

```sh
cd web
PORT=3000 node server.js
```

Open http://localhost:3000. With the server running, test it from a second terminal:

```sh
node test/smoke.mjs http://localhost:3000
```

## Layout

- `server.js`: static files and the mock API under `/api`
- `mock/`: synthetic documents, answer routing and the calculator registry
- `public/`: the front end (plain JavaScript modules and CSS)
- `Dockerfile`, `docker-compose.yml`, `ship.sh`: deployment behind an existing Traefik. The compose file expects the external Docker network `skillone_default`; change it to match your server.

To connect the real pipeline, replace the `mock/` calls in `server.js` and keep the response shapes.
