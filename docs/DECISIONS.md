# Decisioni di Architettura e Design (ADR)

## D001 — Il playlist manager viene prima del Composer
Il generatore estemporaneo di playlist e' fuori dal perimetro iniziale. Il valore principale e' tenere ordinata una libreria musicale che cresce continuamente nel tempo.

## D002 — Tassonomia libera, con preset modificabili
Le categorie iniziali sono suggerimenti. L'utente puo' creare, rinominare, abilitare e disabilitare tag e playlist di destinazione tramite l'interfaccia.

## D003 — Python nativo con chiamate dirette, non runtime Hermes
L'app usa un client Python proprio con le API ufficiali Spotify 2026 e conserva autonomamente le credenziali OAuth, evitando dipendenze da runtime esterni.

## D004 — Revisione prima della scrittura su Spotify
La classificazione genera proposte. Il servizio che modifica Spotify riceve solo proposte esplicitamente approvate dall'utente, garantendo un audit trail completo.

## D005 — Audio come estensione a Zero-Storage
Qualunque elaborazione audio avviene tramite streaming effimero in memoria, senza acquisizione o memorizzazione persistente di registrazioni musicali protette da copyright.

## D006 — Accesso privato su Tailscale
Sia in sviluppo che in produzione con Docker, l'app e' accessibile esclusivamente tramite l'interfaccia di rete privata Tailscale. Nessuna porta e' esposta su interfacce pubbliche.

## D007 — Identita' tramite Spotify OAuth
Non esistono credenziali separate per l'applicazione. L'identita' coincide con il profilo Spotify autorizzato.

## D008 — Documentazione interna e specifiche strutturate
L'architettura, le decisioni e le specifiche precedono il codice e sono versionate nella cartella `docs/` e tracciate con gli agent skills.

## D009 — Autenticazione Spotify PKCE Unificata con Headless Manual Paste (da `syncer`)
- **Contesto**: In ambienti headless, server remoti o container Docker su Tailscale, l'intercettazione automatica del callback via browser locale puo' risultare complessa o inaccessibile.
- **Decisione**: Adottare il pattern implementato in `cookkie03/syncer` (`spotify-backup/auth_helper.py`):
  1. OAuth 2.0 PKCE puro (`code_verifier` a 128 char + SHA256 base64url `code_challenge`), senza `CLIENT_SECRET`.
  2. Duplice modalita': flusso web automatico (`/auth/login`) e flusso headless a due passi in cui l'utente visita il link di autorizzazione e incolla l'URL di redirect nel terminale o nella UI.
  3. Token cache persistente con permessi `0600` e auto-refresh trasparente.

## D010 — Pipeline 1: Sincronizzazione Bidirezionale con Riconciliazione a 3 Vie (3-Way Merge)
- **Contesto**: Sia l'app mobile Spotify che la dashboard di Curator possono modificare playlist, item e ordinamento contemporaneamente nello stesso intervallo di tempo.
- **Decisione**: Implementare un motore di sincronizzazione bidirezionale basato su:
  1. Snapshot base comune memorizzato in SQLite (`last_synced_snapshot_id`).
  2. Rilevamento modifiche remote tramite `snapshot_id` e modifiche locali tramite tabella outbox `pending_mutations`.
  3. Algoritmo di risoluzione dei conflitti non distruttivo (LWW-Element-Set): unione delle nuove aggiunte da entrambi i lati; le cancellazioni locali hanno precedenza sulle tracce pregresse ma non su quelle appena aggiunte da Spotify; registrazione puntuale di ogni conflitto in `sync_conflicts_log`.

## D011 — Pipeline 2: Audio Streaming Effimero via yt-dlp con "Zero Disk Storage"
- **Contesto**: Conservare file musicali su disco comporta saturazione di storage (centinaia di GB) e implicazioni legali/copyright.
- **Decisione**: Streaming audio effimero a ciclo chiuso:
  1. `yt-dlp` risolve l'audio della traccia e lo invia direttamente sullo `stdout` (`-o -`).
  2. `ffmpeg` riceve lo stream in memoria tramite pipe e decodifica solo finestre strategiche (3 segmenti da 30s) in buffer RAM / `/dev/shm`.
  3. I modelli estraggono feature, tag ed embeddings direttamente dal buffer in RAM.
  4. Il buffer viene distrutto immediatamente nel blocco `try...finally`. Nessun file `.mp3`, `.wav` o `.m4a` rimane memorizzato sul disco.

## D012 — Classificazione Audio Multi-Modello (Essentia, CLAP Zero-Shot, MERT, PENN)
- **Contesto**: Un solo modello non copre contemporaneamente la precisione ritmica, l'armonia, la classificazione aperta per mood/sensazioni e l'analisi vocale.
- **Decisione**: Architettura multi-modello a livelli (*tiered execution*):
  1. *Tier 1 (Essentia Core)*: Estrazione ultra-rapida su CPU di BPM, Camelot Key (es. 8A), LUFS e dinamica.
  2. *Tier 2 (CLAP LAION/MS)*: Zero-shot audio tagging mediante calcolo della *cosine similarity* tra l'audio embedding e prompt testuali liberi di genere/mood/sensazione.
  3. *Tier 3 (MERT)*: Embeddings musicali densi (768d) per similarity search k-NN e clustering automatico di libreria.
  4. *Tier 4 (PENN)*: Analisi neurale ad alta frequenza del pitch ($f_0$) e stima del rapporto vocale/strumentale.

## D013 — Modello Asimmetrico Playlist: Target ("Da tenere") vs Intake ("Da riorganizzare")
- **Contesto**: Le playlist personali hanno scopi diversi: alcune sono collezioni definitive tematiche, altre sono raccoglitori temporanei (Release Radar, Discover Weekly, Inbox).
- **Decisione**: Classificare esplicitamente ogni playlist nel database con il campo `role`:
  1. `target`: Playlist di destinazione stabili, provviste di profilo di tag e parametri attesi.
  2. `intake`: Playlist temporanee di cattura brani; le loro tracce vengono analizzate e proposte per lo smistamento nelle Target.
  3. `archive`: Playlist dismesse o escluse dalla scansione attiva.
  Tassonomia dei tag ortogonale: Tecnici, Generi, Mood emotivo, Sensazione/Contesto d'uso.

## D014 — Schemi SQL in Bozza Evolutiva guidata dai Metadati Reali
- **Contesto**: Fissare colonne statiche prima di aver visto l'intera estensione dei payload remoti porta a continue migrazioni distruttive.
- **Decisione**: `docs/SCHEMA.md` resta in stato di **bozza architetturale (WIP)** finché non verranno campionati e documentati sul campo:
  1. Tutti i metadati disponibili da Spotify Web API;
  2. Tutti i metadati estratti da `yt-dlp` (inclusi testo brano/lyrics se presenti, descrizioni, capitoli e tag video);
  3. L'esatto dizionario di output della pipeline multi-modello (Essentia, CLAP, MERT, PENN).

## D015 — Qualità della UI/UX: Standard Impeccable & Taste (Co-Design a 4 Mani)
- **Contesto**: Un tool di curation musicale richiede un'esperienza visiva e tattile impeccabile; le interfacce generiche "AI-scaffolded" falliscono sul piano del piacere d'uso e dell'efficienza.
- **Decisione**: Per il frontend si applicano le skill e linee guida di **Taste** e **Impeccable**:
  1. Nessuna UI frettolosa o generica; design curato nei dettagli (spaziature, tipografia ad alto contrasto, feedback tattile, palette elegante scura coerente con l'ascolto musicale).
  2. Progettazione e iterazione del prodotto a 4 mani insieme all'utente prima dell'implementazione definitiva.

---

## Consolidamento 2026-12-08

Le decisioni seguenti risolvono i conflitti emersi tra README, ARCHITECTURE, AUTH,
SCHEMA, AUDIO_MODELS_STUDY, DEPLOYMENT, issue #1 e codice. Dove una decisione
precedente e' modificata, quella nuova prevale. Piano operativo: `docs/PRODUCTION_PLAN.md`.

## D016 — Sync: pull completo da Spotify, push solo da proposte approvate (modifica D010)
- **Conflitto**: D010 prevede push di qualunque mutazione locale (anche riordino); D004 e il principio "nessuna mutazione invisibile" ammettono solo scritture approvate.
- **Decisione**: Spotify -> DB e' un pull incrementale basato su `snapshot_id`. DB -> Spotify avviene solo tramite proposte `approved`, che sono l'outbox (`pending_mutations` coincide con la coda di applicazione). Prima di applicare si rilegge lo snapshot remoto: se la traccia non e' piu' nella playlist Intake o e' gia' nella Target, la mutazione viene saltata e registrata in `sync_conflicts_log`. Le aggiunte remote non vengono mai cancellate. Il riordino locale e' fuori dalla v1.

## D017 — Semantica "sposta" configurabile per playlist Intake
- **Decisione**: una proposta approvata aggiunge sempre la traccia alla Target (`POST /playlists/{id}/items`). La rimozione dalla sorgente avviene solo se la playlist Intake ha `remove_after_move=1` (default 0). Per Brani piaciuti vale `DELETE /me/library`, che richiede `user-library-modify`. Playlist di proprieta' di terzi (Release Radar, Discover Weekly) non vengono mai modificate.

## D018 — Zero storage effettivo: si elimina l'upload audio su disco (applica D005/D011)
- **Conflitto**: il codice salva gli upload in `data/audio/` (`audio_assets`), il volume Compose dichiara `audio/`, il README cita l'"import locale di file audio". Questo contraddice D005 e D011.
- **Decisione**: l'endpoint `POST /api/audio`, la tabella `audio_assets` e la cartella `data/audio/` vengono rimossi. Le clip demo di `generate_demo_audio.py` diventano fixture di test, generate in una directory temporanea. Un test verifica che dopo l'analisi non resti alcun file audio, ne' sul volume ne' in `/tmp`.

## D019 — Rete di produzione: loopback + Tailscale Serve HTTPS (precisa D006)
- **Conflitto**: Compose pubblica HTTP sull'IP Tailscale, ma Spotify accetta solo redirect HTTPS oppure HTTP su loopback `127.0.0.1`. DEPLOYMENT.md cita un endpoint Mac non piu' attuale.
- **Decisione**: host di produzione `debian` (tailnet `your-tailnet`). Il container pubblica solo su `127.0.0.1:8090`. Tailscale Serve espone `https://curator.your-tailnet.ts.net` come servizio `svc:curator`, solo tailnet e mai Funnel, con lo stesso schema dei servizi gia' attivi sull'host. Fallback senza servizio: `https://debian.your-tailnet.ts.net:8790`. Redirect OAuth: `https://curator.your-tailnet.ts.net/auth/callback`. Il flusso manuale usa `http://127.0.0.1:8090/auth/callback` (loopback ammesso da Spotify).

## D020 — Token solo in SQLite, scope minimi (precisa D009)
- **Conflitto**: AUTH.md prevede sia la cache su file `0600` sia il DB, e scope piu' ampi del README (`user-read-email`, `user-top-read`).
- **Decisione**: un'unica fonte, la tabella `spotify_users` nel volume, con file DB `0600`. Scope: `user-read-private`, `user-library-read`, `user-library-modify`, `playlist-read-private`, `playlist-read-collaborative`, `playlist-modify-private`, `playlist-modify-public`. Altri scope si aggiungono solo con una feature che li usa. Il token di `syncer` non va mai riusato: un refresh PKCE lo ruoterebbe e romperebbe il backup.

## D021 — Modelli audio v1: Essentia + CLAP; MERT e PENN dopo un benchmark (modifica D012)
- **Conflitto**: D012 prevede quattro modelli. L'host ha 13 GB di RAM (circa 3 liberi), nessuna GPU, ed e' condiviso con altri servizi. Il principio "minimalismo" chiede di non aggiungere componenti senza un bisogno misurato.
- **Decisione**: v1 = Tier 1 Essentia (BPM, chiave/Camelot, LUFS, danceability, voice/instrumental, EffNet generi e mood) + Tier 2 CLAP (tag zero-shot ed embedding a 512 dimensioni, usato anche per la similarita'). MERT (Tier 3) e PENN (Tier 4) restano dietro feature flag e si attivano solo se il benchmark di matching (D023) migliora almeno di 3 punti di top-1 a parita' di budget RAM (al massimo 2 GB per il worker).

## D022 — Preview in Curation Board tramite embed Spotify
- **Conflitto**: ARCHITECTURE prevede la "preview da stream effimero", la issue #1 esclude la riproduzione incorporata e Spotify non fornisce piu' `preview_url` alle nuove app.
- **Decisione**: con `Spazio` si apre l'embed ufficiale `open.spotify.com/embed/track/{id}`. L'audio ricavato con yt-dlp serve solo all'analisi e non viene mai riprodotto ne' ritrasmesso.

## D023 — Profili Target appresi dai brani gia' presenti, con metrica oggettiva
- **Decisione**: il profilo di una Target si calcola dalle sue tracce: centroide degli embedding CLAP, distribuzione di BPM, chiave e tag. L'utente puo' sovrascriverlo, ma non deve configurarlo per forza. La qualita' si misura con una valutazione leave-one-out sulle Target esistenti (top-1 e top-3) ed e' il gate di rilascio del motore di matching.

## D024 — Schema congelato con migrazioni versionate (attua D014)
- **Decisione**: si campionano prima i payload reali (Spotify, `yt-dlp --dump-json` senza audio, output dei modelli) in `docs/samples/`, ripuliti da token e dati personali non necessari. Poi si congela lo schema v1 con migrazioni SQL numerate (`backend/app/migrations/NNN_*.sql`, `PRAGMA user_version`), WAL e foreign key. La migrazione delle tabelle attuali (`spotify_tracks`, `proposals`, ...) conserva i dati.

## D025 — Co-design UI asincrono (modifica D015)
- **Conflitto**: D015 chiede la progettazione a quattro mani prima dell'implementazione; il piano di produzione deve procedere senza fermarsi.
- **Decisione**: l'agente applica le linee guida Impeccable/Taste. Produce un design brief e due direzioni visive come prototipi, sceglie quella migliore secondo criteri scritti, la implementa e allega screenshot desktop e mobile. Il co-design con l'utente diventa un'iterazione successiva al go-live e non blocca il rilascio.

## D026 — Lo human-in-the-loop resta solo sull'approvazione
- **Decisione**: "produzione senza intervento umano" significa che sviluppo, deploy, sync, analisi e generazione delle proposte procedono da soli. Le scritture su Spotify richiedono sempre l'approvazione esplicita dell'utente (D004). Gli unici passi umani obbligati sono due: registrare il Redirect URI nella Spotify Developer Dashboard e concedere il consenso OAuth una volta.

## D027 — CLAP dal checkpoint LAION originale, non dalla copia Hugging Face (precisa D021)
- **Conflitto**: il piano usa `laion/larger_clap_music` di `transformers`. Lo spike M4 ha mostrato embedding quasi identici per qualsiasi audio: i pesi su Hugging Face non sono addestrati (bias di pooler e proiezione a zero, `logit_scale` circa 0,03; la discussione sul repository lo conferma).
- **Decisione**: si usa il checkpoint musicale originale `music_audioset_epoch_15_esc_90.14.pt` (`lukewys/laion_clap`) con il pacchetto `laion-clap` 1.1.7 (HTSAT-base, embedding a 512 dimensioni). `backend/scripts/slim_clap.py` lo riduce a un state dict float32 senza stato dell'ottimizzatore (da 2,35 GB a 764 MB), caricato con `mmap=True`; `fetch_models.sh` lo scarica e lo riduce. Ogni finestra contribuisce con un ritaglio centrale di 10 s, quindi l'output e' deterministico. `laion-clap` richiede `numpy<2`, per cui tutta l'app fissa `numpy==1.26.4`. Verifica: clic → "a drum beat", sinusoide → "a pure sine tone"; "Levels" → progressive-house, golden-era-edm, euphoric. Il container gira offline: l'immagine include i tre tokenizer che `laion-clap` carica all'import e la config di RoBERTa. Il ramo testuale si costruisce dalla config, senza scaricare i 500 MB di pesi pre-addestrati che il checkpoint sovrascriverebbe; un controllo sulle chiavi mancanti impedisce che resti un peso inizializzato a caso.

## D028 — Stream effimero: `yt-dlp -j` + range seek di ffmpeg (attua D018)
- **Conflitto**: ARCHITECTURE prevede `yt-dlp -o -` in pipe verso ffmpeg. Per tre finestre (20/50/75%) significa scaricare quasi tutto il brano solo per leggerne 90 s.
- **Decisione**: `yt-dlp -j --no-cache-dir` risolve solo i metadati e l'URL del formato audio. Poi ffmpeg apre l'URL con gli header HTTP restituiti, usa `-ss/-t` (richieste range) e scrive PCM float32 a 48 kHz mono su `pipe:1`, che finisce in un buffer numpy. Niente tocca il disco. La scelta del video scarta durate oltre ±7 s, cover, live, remix e versioni non richieste, e preferisce i canali "- Topic". Se non c'e' un candidato affidabile lo stato e' `unmatched`, senza altri tentativi. Il test `test_zero_storage_end_to_end` serve un WAV da un server HTTP in memoria e controlla volume dati, `/tmp`, `/dev/shm` e un `TMPDIR` privato prima e dopo l'analisi.

## D029 — Worker audio in un processo figlio, testo CLAP in un figlio a vita breve
- **Conflitto**: TensorFlow (Essentia) e PyTorch (CLAP) insieme superavano il budget di 2 GB (picco misurato 2150 MB) e un crash o un OOM non deve fermare l'app web.
- **Decisione**: l'analisi gira in un processo `spawn` a lunga durata (modelli caricati una volta, timeout 300 s, kill e respawn se muore); l'app registra `peak_rss_mb` per ogni run. Ogni processo carica solo il ramo CLAP che usa. Il worker tiene il ramo audio. Gli embedding dei prompt del vocabolario si calcolano in un figlio a vita breve con il solo ramo testuale (picco 1,1 GB) e restano in cache in `data/cache/clap-text-<hash>.npy` (vettori, non audio). Dopo il caricamento e dopo ogni traccia si chiama `malloc_trim`; l'immagine imposta `MALLOC_ARENA_MAX=2`. Se il picco di un job supera 1900 MB, il worker viene riciclato. `mem_limit` del container: 4 GB (worker, figlio testo transitorio, web). Misure (`docs/eval/audio-benchmark.md`): picco del worker 1815 MB su sei brani reali (prima 2150 MB con un solo brano), 11,9 s mediani per brano. All'avvio i run rimasti in `streaming` tornano in coda. Il picco si misura per job (`VmHWM` azzerato con `/proc/self/clear_refs` prima di ogni job), altrimenti il picco del caricamento dei modelli (1,73 GB) verrebbe attribuito a ogni job e causerebbe riciclaggi inutili. EffNet usa il grafo `discogs-effnet-bs1` (stessi pesi di `bs64`, embedding identici entro 7e-7), una finestra da 30 s alla volta. Il grafo `bs64` imbottiva ogni finestra da 29 patch a 64: 55% di calcolo sprecato e un transitorio di 356 MB, contro 133 MB e il 17% di tempo in meno con `bs1`. Il figlio testuale viene avviato dal processo principale prima di consegnare il job, perché un processo daemon (il worker) non può generare figli. Se il calcolo fallisce, l'analisi procede senza tag CLAP invece di fallire.

## D030 — Fallback `:8790` attivo finché `svc:curator` non è approvato (attua D019)
- **Conflitto**: `tailscale serve --service=svc:curator` configura il servizio sull'host, ma senza approvazione nella console admin il servizio non riceve un VIP né un record DNS (H3). `https://curator.your-tailnet.ts.net` quindi non risponde. Inoltre l'host che ospita un servizio non risolve il nome dei propri servizi, per cui non può fare da client di verifica.
- **Decisione**: `scripts/serve-tailscale.sh` configura entrambi: `svc:curator`, pronto a funzionare appena approvato, e il fallback `https://debian.your-tailnet.ts.net:8790`, attivo subito, solo tailnet e mai Funnel. Il controllo Funnel considera solo le voci marcate "Funnel on". Finché H3 manca, il login web richiede `CURATOR_PUBLIC_URL=https://debian.your-tailnet.ts.net:8790` e la relativa Redirect URI nella dashboard Spotify; il flusso manuale (`auth_cli.py`, loopback `127.0.0.1:8090`) funziona in ogni caso.

## D031 — Coda audio: prima un campione di ogni Target
- **Conflitto**: con la sola priorità alle Inbox, sul primo sync reale (17.363 brani, 11.700 in Inbox) i membri delle Target sarebbero stati analizzati dopo circa 40 ore. Fino ad allora i profili delle Target non hanno centroide, fascia BPM né tag, e le proposte si basano solo sugli artisti.
- **Decisione**: `enqueue_audio` porta a priorità 20 i primi 25 brani di ogni Target ancora in coda (circa 1.200 brani, 4 ore). Seguono le Inbox (10) e infine il resto. Ricalcolato a ogni sync, non tocca i run già partiti.

## D032 — Rispettare `Retry-After` di Spotify anche quando è lungo
- **Conflitto**: dopo il primo sync completo (circa 500 chiamate in 7 minuti) Spotify ha risposto 429 con `Retry-After` di 5389 s sugli endpoint delle playlist. Lo scheduler ritentava ogni 30 minuti, registrava un fallimento a ogni tentativo e continuava a chiamare l'API durante il blocco.
- **Decisione**: un 429 con `Retry-After` oltre la soglia di retry del client (60 s) mette in pausa il sync di quell'account fino alla scadenza. Durante la pausa nessuna richiesta parte e nessun run fallito viene registrato; il sync manuale risponde 429 con l'orario di ripresa. Lo stato vive in memoria: dopo un riavvio, al massimo un tentativo prima di riattivare la pausa.

## D033 — Fiducia calibrata sulla libreria dell'utente
- **Conflitto**: la fiducia era la quota softmax della Target migliore. Il punteggio fa la media dei soli segnali disponibili, quindi un brano con il solo artista in comune valeva 1,0. Contro altre Target a zero, la quota arrivava al 100%. Sul primo sync reale il 5% delle proposte era al 99–100% con il 21% di accuratezza, e le proposte al 7% erano giuste nell'89% dei casi (ECE 0,506).
- **Decisione**: la fiducia della Target migliore è una probabilità calibrata. Una regressione logistica su quota softmax, punteggio, margine sulla seconda, copertura delle evidenze (quota dei pesi con dati) e punteggio × copertura, adattata con leave-one-out sulle Target dell'utente (`eval_matching.py --db … --calibrate`, 120 brani per Target). Il modello è separato per tipo di evidenza (solo artista: 59% di accuratezza; con audio: 12%) e le feature sono limitate all'intervallo p1–p99 visto in addestramento, così un margine insolito non estrapola al 100%. Le alternative si dividono il resto in proporzione al punteggio, con tetto alla fiducia della migliore. ECE fuori campione 0,041, fiducia massima 94%. Va ricalibrata quando l'analisi audio avanza, perché la copertura cambia. Senza modello in `matching_weights.json` si torna alla quota softmax.

## D034 — Origine delle playlist e autori multipli
- **Conflitto**: l'API Web non restituisce più le playlist di proprietà di Spotify. Quelle "create per te" che l'utente vede nella libreria sono copie salvate sul suo account: proprietario è l'utente e ogni brano risulta aggiunto da lui. Con il solo `is_owned`, "Daily Mix 1" (49 brani) diventava una Target automatica. Campionati i payload reali (sola lettura): nessun campo distingue una copia, salvo che tutti i brani hanno la stessa data di aggiunta.
- **Decisione**: `playlists.origin` vale `mine`, `spotify` o `others`. È `spotify` se il proprietario è `spotify`, oppure se la playlist è dell'utente, il nome segue uno schema dei mix personalizzati (Daily Mix N, Discover Weekly, Release Radar, This Is…, … Mix, … Radio, Blend, Time Capsule, La mia playlist futuristica…) e tutti i brani sono stati aggiunti nello stesso giorno. Una playlist `spotify` o `others` non diventa mai Target in automatico. La correzione dell'utente (`origin_source='manual'`) vince sull'euristica a ogni sync. I permessi di scrittura restano legati a `is_owned` (una copia è comunque modificabile). `contributors` conta gli `added_by` distinti degli elementi. Le playlist lette prima della migrazione vengono rilette 10 per sync (`CONTRIBUTOR_BACKFILL`), per non riaprire il 429 di D032.


## D035 — Gate del matching non raggiunto sui dati reali: fallback
- **Conflitto**: la DoD §5.6 chiede top-3 ≥ 80% e top-1 ≥ 55% in leave-one-out sulle Target reali. La prima misura (54,3% / 66,3%) era distorta: la traccia esclusa restava nei profili delle altre Target che la contengono (il 59% delle tracce delle Target sta in più Target, il 30% in tre o più), e una Target giusta diversa da quella in prova contava come errore. Con la valutazione corretta il risultato è 47,2% / 70,7% su 5217 tracce e 59 Target. Il punteggio artista saturava verso 7 brani: una Target in cui l'artista è 1 brano su 500 pareggiava con una costruita attorno a lui. Moltiplicarlo per la quota dell'artista nella Target (costanti fissate a priori, verificate su due campioni diversi, +8 punti di top-1 su entrambi) porta il risultato a 53,5% / 74,0%: il gate resta non raggiunto. Solo l'8% delle tracce distinte delle Target ha l'analisi audio (712 su 8466; 19% contando ogni presenza in più Target), quindi l'88% dei campioni si basa sul solo artista. Con l'audio il top-1 sale al 54%; a questa copertura CLAP vale +1 punto, tag, BPM e chiave circa zero. Molte Target generate dalla regola automatica (D029) si sovrappongono: per quelle il top-1 è ambiguo per costruzione.
- **Decisione**: il motore resta in produzione con il fallback già previsto dal piano. Nessuna proposta viene applicata senza approvazione esplicita (D017), e la fiducia è calibrata sulla valutazione corretta (ECE 0,048, nessuna proposta al 100%; sopra l'80% è giusta l'84% delle volte), così l'utente può smistare per fiducia. Il gate si rimisura quando l'analisi audio copre almeno l'80% delle tracce distinte delle Target. Con l'ordine attuale della coda (seed delle Target, poi Inbox, poi il resto) e 163 tracce l'ora servono circa 4–5 giorni; si è scelto di dare priorità a tutte le tracce delle Target (`TARGET_MEMBER_PRIORITY`, dopo i seed e prima delle Inbox), circa 43 ore invece di 4–5 giorni, perché senza profili audio delle Target nemmeno l'audio delle Inbox serve a smistare. Si annulla riportando la costante sotto `INTAKE_PRIORITY`. Accorpare le Target sovrapposte resta una scelta dell'utente. Se il gate fallisce anche a copertura piena, si valutano MERT e PENN come da D021, previo consenso dell'utente al download dei modelli. Fino ad allora la DoD §5.6 resta aperta e il report di go-live la segna come tale.
- **Esito (2026-12-10)**: rimisurato quando l'analisi audio ha raggiunto l'80% delle tracce distinte delle Target, con la stessa valutazione corretta: **59,0% top-1, 81,1% top-3** su 4911 tracce e 56 Target, gate superato (`docs/eval/matching-real-2026-12-10.md`). Una misura intermedia al 23% di copertura dava 55,8% / 77,0%: il miglioramento viene dall'audio, non da un cambio del modello. Senza CLAP il top-1 scende di 2,5 punti; tag, BPM e chiave restano circa a zero. Calibrazione rifatta sugli stessi campioni: ECE 0,016, nessuna proposta al 100%, fiducia massima 95%. MERT e PENN non servono e non vengono scaricati. La DoD §5.6 è chiusa.
