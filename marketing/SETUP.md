# Somen agenttiputki: käyttöönotto-opas

Tämä opas kertoo tarkalleen, mitä tilejä, sovelluksia, tokeneita ja oikeuksia tarvitaan. Kun kohdat 1–6 on tehty, putki julkaisee itsenäisesti Instagramiin, Facebookiin, X:ään ja TikTokiin.

## Miten putki toimii

```
 Suunnittelija-agentti (Claude)        maanantaisin + viikonloppuna seuraava viikko
   └─ viikon kalenteri: päivät, kellonajat, alustat, konseptit, diat
 Rakentaja (36 h ennen julkaisua)
   ├─ kuvat: 4:5 feed-kuvat + 9:16 pystykuvat (Pillow, paitamockup + tekstipäällys)
   ├─ video: 9:16 slideshow (ffmpeg, zoom + häivytys, valinnainen musiikki)
   ├─ alustakohtaiset kirjoittaja-agentit: IG, FB, X, TikTok (Claude)
   └─ QA-agentti tarkistaa jokaisen tekstin + sääntötarkistus koodissa
 Julkaisija (30 min välein)
   └─ turvatarkistukset -> lataus mediasäilöön -> julkaisu API:lla -> loki
```

Komento `python run.py tick` tekee kaiken tarpeellisen ja on turvallista ajaa kuinka usein tahansa.

## Tee nämä (Noah)

### 1. Claude API -avain
1. https://console.anthropic.com → Billing: lisää maksutapa ja vaikka 20 $ saldoa.
2. API Keys → Create Key → `ANTHROPIC_API_KEY`.

Kulut (arvio): noin 30 postausta viikossa × 4 alustaa × kirjoittaja + QA ≈ 250 kutsua viikossa, eli suunnilleen 30–60 $/kk Opus 5.5:llä. Halvemmaksi saa vaihtamalla `config.yaml`:ssa `writer_model: claude-sonnet-5-5`.

### 2. Mediasäilö (Cloudflare R2), noin 10 min
Instagram ja TikTok eivät ota tiedostoja vastaan suoraan, vaan hakevat ne julkisesta osoitteesta.
1. Cloudflare → R2 → Create bucket (esim. `brand-media`).
2. Bucket → Settings → Custom Domains → lisää esim. `media.<sinun-domainisi>` (domainin pitää olla Cloudflaressa; Shopify-domainin aliverkkotunnus käy).
3. R2 → Manage API Tokens → Create token, oikeus **Object Read & Write** tälle bucketille.
4. `.env`: `MEDIA_S3_ENDPOINT` (muotoa `https://<account_id>.r2.cloudflarestorage.com`), `MEDIA_S3_BUCKET`, `MEDIA_S3_ACCESS_KEY_ID`, `MEDIA_S3_SECRET_ACCESS_KEY`, `MEDIA_PUBLIC_BASE_URL=https://media.<domain>`.

Ilmainen kiintiö (10 GB) riittää hyvin.

### 3. Instagram + Facebook (Meta), noin 30 min
Esivaatimukset: Instagram on **Business- tai Creator-tili**, ja se on yhdistetty Facebook-sivuun (IG → Asetukset → Tilin tyyppi ja työkalut / Accounts Center).

1. **Business Portfolio**: https://business.facebook.com → luo yritys, jos ei ole. Lisää sinne Facebook-sivu ja Instagram-tili (Settings → Accounts).
2. **Sovellus**: https://developers.facebook.com/apps → Create App → tyyppi **Business** → liitä se Business Portfolioosi.
3. Lisää sovellukseen tuotteet: **Instagram** (vaihtoehto "API setup with Facebook login") ja **Facebook Login for Business**.
4. **System User**: Business Settings → Users → System users → Add → rooli **Admin**.
   - Assign assets: Facebook-sivu (**Full control**), Instagram-tili (full control) ja sovellus (**Manage app**).
5. Generate New Token → valitse sovellus → Token expiration **Never** → oikeudet:
   - `instagram_basic`
   - `instagram_content_publish`
   - `pages_show_list`
   - `pages_read_engagement`
   - `pages_manage_posts`
   - `business_management`
6. `.env`: `META_ACCESS_TOKEN=<token>`, `META_PAGE_ID=<sivun ID>` (sivun Tietoja-osiosta tai Business Settingsistä).
7. Aja `python run.py check`: se tulostaa `IG_USER_ID=...`, kopioi se `.env`:iin.
8. Sovellus → App Mode: **Live** (vaatii tietosuojaselosteen URL:n; Shopifyn tietosuojasivu käy).

Omiin tileihin julkaiseminen System Userilla ei vaadi Metan App Review'ta. Instagramin raja on 100 API-julkaisua vuorokaudessa, ja putki tarkistaa sen ennen jokaista julkaisua.

### 4. X, noin 15 min
1. https://developer.x.com → Developer Portal → luo Project + App.
2. App → **User authentication settings** → App permissions: **Read and write** (tyyppi "Web App, Automated App or Bot"; callback-/website-URL:ksi käy kaupan osoite).
3. Keys and tokens:
   - API Key and Secret → `X_API_KEY`, `X_API_SECRET`
   - Access Token and Secret → `X_ACCESS_TOKEN`, `X_ACCESS_TOKEN_SECRET`
   - **Luo Access Token vasta kohdan 2 jälkeen**, muuten se on vain lukuoikeuksinen.
4. Tarkista X:n hinnoittelu Developer Portalista: ilmaisen tason kirjoituskiintiö on pieni, ja maksullinen taso tai käytön mukainen veloitus voi olla tarpeen. Config-oletus on 14 postausta viikossa.

### 5. TikTok, noin 20 min + auditointi
1. https://developers.tiktok.com → Manage apps → Connect an app (yritystilillä).
2. Lisää tuotteet **Login Kit** ja **Content Posting API**. Kytke Content Posting API:ssa päälle **Direct Post**.
3. Scopet: `user.info.basic`, `video.upload`, `video.publish`.
4. Login Kit → Redirect URI: esim. `https://<kauppa>/pages/tiktok` (sivun ei tarvitse tehdä mitään) → sama arvo `.env`:iin `TIKTOK_REDIRECT_URI`.
5. **URL properties** → vahvista mediasäilön domain (`media.<domain>`). Ilman tätä TikTok ei hae kuvia.
6. `.env`: `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`.
7. Aja `python run.py tiktok-auth`, avaa linkki, kirjaudu brändin TikTok-tilillä, kopioi osoiteriviltä `code=...` ja aja `python run.py tiktok-auth --code <koodi>`.
8. Lähetä sovellus auditointiin (Submit for review). Ennen hyväksyntää:
   - `mode: inbox` (oletus): postaukset menevät TikTok-sovelluksen postilaatikkoon luonnoksina. Julkaiset ne yhdellä napautuksella ja voit samalla lisätä trendimusiikin.
   - Auditoinnin jälkeen aseta `config.yaml`:ssa `mode: direct` ja `.env`:ssä `TIKTOK_AUDITED=1`, jolloin julkaisu on täysin automaattinen.

### 6. Brändin tiedot
`config.yaml` → `brand`: nimi, somekahva, kaupan osoite. Jos Shopifyn tuoteosoitteet poikkeavat muodosta `/products/<slug>`, lisää `url:` tuotteille `catalog.yaml`:iin. Lisää bioihin teksti *"Unofficial fan merch. Not affiliated with Anthropic."*

## Ajaminen

### Paikallinen testi (toimii jo nyt ilman tilejä)
```bash
cd marketing
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt          # lisäksi ffmpeg: brew install ffmpeg / apt install ffmpeg
cp .env.example .env                     # DRY_RUN=1
python run.py demo                       # kuvat, videot ja tekstit kansioon output/
python run.py status
```

### Tuotanto: valitse toinen
- **A. Pieni palvelin (suositus, noin 4 €/kk, esim. Hetzner)**: kopioi `marketing/` ja `designs/`, asenna kuten yllä ja lisää `deploy/crontab.txt`:n rivi. Tila pysyy palvelimella.
- **B. GitHub Actions (ilmainen)**: **yksityinen** repo, jonka juuressa ovat `marketing/` ja `designs/`. Siirrä `marketing/.github/` repon juureen, lisää `.env`:n arvot Actions-salaisuuksiksi ja muuttuja `DRY_RUN=0`. TikTokille aja `tiktok-auth` ensin koneellasi ja tallenna refresh token salaisuudeksi `TIKTOK_REFRESH_TOKEN`.

Kun `python run.py check` näyttää kaikille ✓, aseta `DRY_RUN=0`. Siitä eteenpäin kaikki julkaistaan automaattisesti.

## Turvamekanismit (ilman ihmisen hyväksyntää)
| Mekanismi | Mitä tekee |
|---|---|
| QA-agentti | Claude tarkistaa jokaisen tekstin: ei virallisuusväitteitä Anthropicin kanssa, ei harhaanjohtavia tarjouksia, ei loukkaavaa sisältöä, alustan muoto. Korjaa tai hylkää. |
| Sääntötarkistus | Kielletyt ilmaukset (`config.yaml`), merkkirajat (X 280), ei linkkejä IG/TikTok-teksteissä. |
| Duplikaatit | Samaa kuvasarjaa tai yli 88 % samankaltaista tekstiä ei julkaista 30 päivän sisällä. |
| Rajoitukset | Päiväkohtainen maksimi ja minimiväli per alusta, IG:n oma 24 h kiintiö tarkistetaan. |
| Katkaisija | 3 peräkkäistä virhettä → alusta tauolle 24 h. Yksittäistä postausta yritetään enintään 2 kertaa. |
| Myöhästyneet | Yli 3 h myöhässä olevaa postausta ei julkaista vanhentuneena. |
| Hätäjarru | `python run.py pause` tai `PAUSE=1` pysäyttää kaikki julkaisut heti. `resume` jatkaa. |
| Loki | Kaikki tapahtumat ja Claude-kutsujen tokenimäärät: `state/events.log` ja `state/state.db`. |
| Varasuunnitelma | Jos Claude API ei vastaa, suunnitelma ja tekstit tehdään pohjista (QA:ta ei silloin ajeta). |

## Rajoitukset, jotka kannattaa tietää
- **Musiikki**: API:t eivät voi lisätä trendiääniä. TikTok-kuvakaruselleihin lisätään automaattinen musiikki (`auto_add_music`). Videoihin voit pudottaa rojaltivapaita kappaleita kansioon `assets/music/`.
- **X ja video**: X saa videopostauksista kuvat (max 4) videon sijaan.
- **Uudet tilit**: julkaise jokaiselle tilille muutama postaus käsin ennen automaatiota. Täysin uuden tilin heti alkava API-julkaisu voi laukaista roskapostisuodattimia.
- **Mockupit**: kuvat piirretään nyt designien painotiedostoista. Kun Printful-tuotteet on luotu, tallenna oikeat mockupit nimellä `assets/mockups/<slug>_<black|white>.png`, niin niitä käytetään automaattisesti.

## Päivittäinen käyttö
```bash
python run.py status        # kalenteri + viimeisimmät julkaisut
python run.py plan --next   # suunnittele seuraava viikko heti
python run.py pause         # hätäjarru
tail -f state/events.log    # loki
```
