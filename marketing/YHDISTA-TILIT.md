# Tilien yhdistäminen: kertaluonteinen lupa, sen jälkeen täysin automaattinen

Teet jokaisen vaiheen kerran. Painat "Allow", kopioit avaimen ja tallennat sen **suoraan GitHubin salaisuuksiin**. Älä liitä avaimia tai salasanoja chattiin.
Kun vaiheet on tehty, putki julkaisee itse. Instagramin token uusiutuu automaattisesti 7 päivän välein ja TikTokin token joka päivä, joten kirjautumista ei tarvita uudelleen.

**Salaisuuksien paikka:** yksityinen GitHub-repo → Settings → Secrets and variables → Actions → *New repository secret*. Alla on lihavoituna jokaisen salaisuuden nimi.

---

## Vaihe 1: Claude API (ohita – ilmainen tila käytössä)
Putki käyttää valmista tekstipankkia (`content_bank.yaml`), joten Claude-avainta ei tarvita. Uusi tekstierä: pyydä Claudelta projektissa.
Jos haluat myöhemmin agenttien kirjoittavan tekstit itse: tallenna **ANTHROPIC_API_KEY** ja vaihda `config.yaml`:ssa `use_api: true` (noin 10–25 $/kk).

## Vaihe 2: Kuvien julkinen säilö, Cloudflare R2 (10 min)
Instagram hakee kuvat julkisesta osoitteesta, joten ne tarvitsevat säilön.
1. https://dash.cloudflare.com → luo ilmainen tili → **R2 Object Storage** → *Create bucket* → nimi `tokendrip-media`.
2. Bucket → **Settings** → *Public Development URL* → **Enable**. Kopioi osoite (muotoa `https://pub-xxxx.r2.dev`).
3. R2-etusivu → **Manage API tokens** → *Create Account API token* → oikeus **Object Read & Write**, vain bucket `tokendrip-media`.
4. Tallenna salaisuudet:
   - **MEDIA_S3_ENDPOINT** = `https://<Account ID>.r2.cloudflarestorage.com` (Account ID näkyy R2-sivun oikeassa reunassa)
   - **MEDIA_S3_BUCKET** = `tokendrip-media`
   - **MEDIA_S3_ACCESS_KEY_ID** ja **MEDIA_S3_SECRET_ACCESS_KEY** (tokenin luonnin jälkeen näkyvät arvot)
   - **MEDIA_PUBLIC_BASE_URL** = kohdan 2 osoite

## Vaihe 3: Instagram @tokendripshop (10 min, ei vaadi Facebook-sivua)
1. Kirjaudu https://developers.facebook.com omalla Facebook-tunnuksellasi → *Get started*, jos teet tämän ensimmäistä kertaa.
2. **My Apps → Create app**.
   - Nimi: `Token Drip Publisher`
   - Käyttötapaus: **Manage messaging & content on Instagram**
   - Business portfolio: voit ohittaa.
3. Avaa sovelluksessa **Instagram → API setup with Instagram login**.
4. **App roles → Roles → Add people → Instagram Tester** → `tokendripshop`.
   Hyväksy kutsu Instagramissa: Profiili → ☰ → *Website permissions / Apps and websites* → **Tester invites** → Accept.
   (Jos kutsuvalikkoa ei löydy sovelluksesta, sama onnistuu selaimessa instagram.com → Asetukset → Apps and websites.)
5. Takaisin kohtaan *API setup with Instagram login* → **1. Generate access tokens** → *Add account* → kirjaudu @tokendripshop → **Allow**.
   Hyväksy oikeudet `instagram_business_basic` ja `instagram_business_content_publish`.
6. Paina tilin vierestä **Generate token** → kopioi token → tallenna nimellä **IG_ACCESS_TOKEN**.

Sovelluksen voi jättää Development-tilaan, koska julkaiset vain omalle tilillesi. Metan tarkistusta (App Review) ei tarvita.

## Vaihe 4: TikTok @tokendripshop (15 min + TikTokin tarkistus)
1. https://developers.tiktok.com → kirjaudu → **Manage apps → Connect an app** (Individual developer käy).
2. Täytä sovelluksen tiedot: nimi `Token Drip Publisher`, kuvake (esim. `marketing/brand/pfp_white-on-black.png`) ja lyhyt kuvaus.
3. **Add products**: **Login Kit** ja **Content Posting API**. Kytke Content Posting API:ssa päälle **Direct Post**.
4. **Scopes**: `user.info.basic`, `video.upload`, `video.publish`.
5. **Login Kit → Redirect URI**: `<MEDIA_PUBLIC_BASE_URL>/tiktok-callback` (esim. `https://pub-xxxx.r2.dev/tiktok-callback`).
   Sivua ei tarvitse olla olemassa, koska koodi luetaan osoiteriviltä.
6. Ylhäältä **Sandbox** → *Create sandbox* → **Target users** → lisää @tokendripshop. Tämä toimii ilman tarkistusta.
7. Tallenna salaisuudet **TIKTOK_CLIENT_KEY** ja **TIKTOK_CLIENT_SECRET** (*App details*) sekä **TIKTOK_REDIRECT_URI** (kohdan 5 osoite).
8. Kertakirjautuminen GitHubissa:
   1. **Actions → tiktok-auth-link → Run workflow**. Avaa ajon yhteenvedosta linkki ja hyväksy @tokendripshop-tilillä (**Authorize**).
   2. Selain siirtyy osoitteeseen, joka näyttää virhesivulta. **Se on normaalia.** Kopioi osoiteriviltä `code=` ja `&`-merkin välinen osa.
   3. Tee seuraava **5 minuutin sisällä**: **Actions → tiktok-auth → Run workflow** → liitä koodi → Run.
9. Myöhemmin, kun domain on ostettu: lisää sovellukseen käyttöehtojen ja tietosuojan URL:t ja lähetä se tarkistukseen (**Submit for review**).
   - **Ennen hyväksyntää** postaukset menevät TikTok-sovelluksesi **postilaatikkoon luonnoksina**. Julkaiset ne yhdellä napautuksella ja voit samalla lisätä trendimusiikin.
   - **Hyväksynnän jälkeen** julkaisu on täysin automaattinen. Silloin vaihdetaan asetus `mode: direct` ja muuttuja `TIKTOK_AUDITED=1`.

## Vaihe 5: X @tokendripshop (10 min)
1. Kirjaudu @tokendripshop-tilillä osoitteeseen https://developer.x.com → **Sign up / Developer Portal** → hyväksy ehdot.
   Kuvaukseksi käy esim. "Posting our own brand's product updates and humor posts to our account."
2. Portaali → **Projects & Apps** → avaa valmiina oleva sovellus tai luo uusi.
3. Sovellus → **User authentication settings → Set up**:
   - App permissions: **Read and write**
   - Type of App: **Web App, Automated App or Bot**
   - Callback URI ja Website URL: `<MEDIA_PUBLIC_BASE_URL>` (sama R2-osoite kuin vaiheessa 2)
   - Save
4. **Keys and tokens** → tallenna salaisuudet:
   - API Key and Secret → *Regenerate* → **X_API_KEY** ja **X_API_SECRET**
   - Access Token and Secret → *Generate* → **X_ACCESS_TOKEN** ja **X_ACCESS_TOKEN_SECRET**
   - **Generoi Access Token vasta kohdan 3 jälkeen.** Muuten se saa vain lukuoikeudet ja julkaisu epäonnistuu.
5. Nämä avaimet eivät vanhene, joten erillistä kirjautumista ei tarvita.
6. Tarkista portaalista X:n API-hinnoittelu. Ilmaisen tason julkaisukiintiö on pieni, joten postausmäärä saattaa vaatia maksullisen tason tai käyttöön perustuvat krediitit. Putki käyttää oletuksena enintään 3 postausta päivässä.

## Vaihe 6: Päälle
Kun salaisuudet on tallennettu, kerro minulle. Ajan testijulkaisun ja tarkistan tilien yhteydet. Sen jälkeen asetan muuttujan **DRY_RUN = 0** (Settings → Variables), ja julkaisu alkaa.

---
**Hätäjarru:** Settings → Variables → **PAUSE = 1** pysäyttää kaikki julkaisut seuraavasta ajosta alkaen.
