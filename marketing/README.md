# Marketing: autonominen somen agenttiputki

Suunnittelee, tekee kuvat/videot/tekstit ja julkaisee Instagramiin, Facebookiin, X:ään ja TikTokiin ilman manuaalista hyväksyntää.

- **Käyttöönotto:** [SETUP.md](SETUP.md)
- **Asetukset:** `config.yaml` (brändi, julkaisutahti, turvarajat), `catalog.yaml` (tuotteet)
- **Salaisuudet:** `.env` (pohja: `.env.example`)

```
run.py                      komentorivi (tick, plan, build, publish, status, check, demo, pause)
pipeline/planner.py         suunnittelija-agentti: viikon kalenteri ja konseptit
pipeline/writers.py         alustakohtaiset kirjoittaja-agentit + QA-agentti + sääntötarkistus
pipeline/assets.py          mockupit, tekstipäällys, karusellit, 9:16-videot (Pillow + ffmpeg)
pipeline/publishers/        Instagram & Facebook (Graph API), X (API v2), TikTok (Content Posting API)
pipeline/runner.py          orkestrointi ja turvamekanismit
pipeline/state.py           SQLite-tila, duplikaattitarkistus, loki
pipeline/storage.py         julkinen mediasäilö (Cloudflare R2 / S3)
.github/workflows/          GitHub Actions -ajastus (vaihtoehto palvelimelle)
deploy/crontab.txt          cron-ajastus palvelimelle
```

Nopea testi ilman tilejä: `pip install -r requirements.txt && python run.py demo --offline`
