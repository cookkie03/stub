# Audio intelligence: modelli, struttura temporale ed emozioni

> **Stato: proposta architetturale / da valutare.** Questo documento definisce direzioni per implementazioni future. Non implica che i modelli siano già integrati o che le relative funzionalità facciano parte dell'MVP.

## Obiettivo

Aggiungere, in una fase successiva, segnali audio capaci di migliorare:
- classificazione di genere e sottogenere;
- distinzione tra tracce musicalmente simili ma con carattere diverso;
- descrizione del carattere emotivo e dell'energia;
- assegnazione personalizzata alle playlist-destinazione.

La classificazione basata su Spotify metadata, regole e feedback deve continuare a funzionare anche senza analisi audio. L'audio è un livello incrementale, non una dipendenza del flusso di sincronizzazione.

## 1. Rappresentazioni musicali: MERT-v2-FullSong + MuQ

### Candidati

**MERT-v2-FullSong**
- Encoder musicale bidirezionale con contesto dell'intera traccia.
- Supporta registrazioni di circa 30–360 secondi.
- Input mono a 24 kHz; output con rappresentazioni a 25 frame/s e dimensione 1024.
- Candidato principale per rappresentazioni temporali e globali della traccia.

**MuQ**
- Music foundation model self-supervised, con checkpoint open-source da circa 300M parametri.
- Candidato alternativo/complementare per ottenere una seconda rappresentazione musicale.
- Richiede audio a 24 kHz.
- Non confondere MuQ con **MuQ-MuLan**: quest'ultimo è un modello separato di embedding congiunto musica-testo, più grande (circa 700M parametri), da considerare eventualmente per il matching semantico audio/testo.

### Strategia consigliata: ensemble sperimentale

Non assumere che la fusione migliori automaticamente i risultati. I due modelli hanno obiettivi di pretraining e spazi di embedding diversi.

Valutare almeno quattro configurazioni sullo stesso insieme di tracce etichettate:
1. MERT-v2-FullSong da solo;
2. MuQ da solo;
3. fusione delle rappresentazioni (ad esempio concatenazione dopo normalizzazione, oppure fusione tardiva degli score);
4. baseline metadata + feature Essentia.

La fusione deve avvenire nel classificatore/ranker downstream, non tramite media ingenua di embedding appartenenti a spazi diversi. Conservare anche gli output separati per poter fare ablation e capire quale modello contribuisce davvero.

**Criterio decisionale:** mantenere l'ensemble solo se migliora in modo misurabile la qualità delle assegnazioni alle playlist rispetto al modello singolo, tenendo conto di latenza, memoria e costo di inferenza. Se MuQ non aggiunge valore, non va mantenuto solo perché è un altro foundation model.

### Ruolo di Essentia e Discogs-EffNet

Essentia rimane il framework di elaborazione audio e feature extraction, non un modello concorrente a MERT o MuQ. Usarlo per:
- BPM, beat e onset;
- tonalità e caratteristiche armoniche;
- loudness, dinamica e feature spettrali/timbriche;
- esecuzione dei modelli supportati dal suo ecosistema.

Discogs-EffNet resta un candidato specializzato per classificazione multi-label di stili Discogs (circa 400 classi nel modello standard) e per estrazione di embedding. È complementare alle rappresentazioni generaliste, ma va valutato sul catalogo reale e sulla tassonomia effettiva delle playlist.

CLAP / modelli audio-testo restano un livello semantico separato: utili per confrontare audio e descrizioni testuali, ma similarity score non equivale a probabilità né a una classificazione affidabile senza calibrazione. La scelta tra CLAP e varianti successive va verificata con benchmark dedicato.

## 2. Analisi temporale della traccia

**Valore atteso: alto per il caso d'uso EDM/elettronica, ma da introdurre dopo una baseline di classificazione.**

La media globale di una traccia può nascondere differenze importanti. Due brani possono condividere genere, BPM ed energia media, ma avere progressioni e payoff molto diversi.

Feature/segmenti da investigare:
- durata e caratteristiche dell'intro;
- build-up e crescita della tensione;
- drop: timing, intensità e variazione rispetto alla sezione precedente;
- break e breakdown: durata e densità;
- progressione dell'energia lungo la traccia;
- outro e caratteristiche della transizione in uscita;
- ripetitività e complessità della struttura.

MERT-v2-FullSong può fornire sequenze di embedding contestualizzate nel brano; Essentia può fornire feature a finestre e segnali ritmici/dinamici. Un modulo successivo dovrà segmentare e interpretare queste sequenze.

**Attenzione:** MERT-v2-FullSong non va considerato automaticamente un detector di intro, build-up o drop. Gli embedding sono rappresentazioni, non etichette strutturali. La rilevazione delle sezioni richiede algoritmi o modelli specifici, definizioni operative e validazione manuale su un campione di brani.

Possibili descrittori derivati:
- `intro_duration`
- `build_up_count`
- `first_drop_time`
- `drop_intensity`
- `break_duration`
- `energy_progression`
- `outro_duration`

Questi descrittori dovrebbero essere usati come segnali aggiuntivi del classificatore, non come regole rigide di assegnazione.

## 3. Modellazione del carattere emotivo e delle sensazioni

**Valore atteso: alto per distinguere playlist che rappresentano contesti e sensazioni differenti.** Non ridurre il concetto a un singolo campo `mood`.

### Tre concetti da tenere separati

1. **Track emotion / perceived character:** ciò che la traccia sembra esprimere o comunicare.
2. **Listener response:** ciò che il singolo ascoltatore prova effettivamente. Non è deducibile con certezza dal solo audio.
3. **Desired emotion / listening intent:** come l'utente vorrebbe sentirsi in un determinato momento o contesto. È un input personale e contestuale, non una proprietà intrinseca del brano.

La prima versione dovrebbe concentrarsi sul carattere percepito della traccia e imparare progressivamente le preferenze dell'utente tramite feedback.

### Profilo multidimensionale candidato

Dimensioni emotive da esplorare:
- valence (da negativo a positivo);
- arousal (da calmo a attivante);
- euforia;
- nostalgia;
- malinconia;
- dreaminess / carattere sognante;
- tensione;
- aggressività;
- calore;
- intimità;
- giocosità;
- senso di trionfo.

Dimensioni di carattere musicale, da mantenere distinte dalle emozioni:
- energia e intensità ritmica;
- groove (straight, swing, rolling);
- densità;
- complessità melodica;
- brillantezza / oscurità timbrica;
- organicità / carattere elettronico;
- spazialità (dry / spacious);
- presenza e intensità vocale.

Le dimensioni sono ipotesi di schema, non output già disponibili o validati. Non tutte devono necessariamente essere predette da un singolo modello. Alcune possono derivare da feature audio, altre da modelli pre-addestrati, altre ancora dal feedback.

### Supervisione e personalizzazione

Prevedere un sistema multi-label o multi-dimensionale, con score e confidenza, anziché una singola classe esclusiva. Le emozioni possono coesistere (ad esempio nostalgia ed euforia).

Distinguere sempre:
- score stimato dal modello;
- preferenza appresa per quello specifico utente;
- eventuale intenzione di ascolto dichiarata dall'utente.

Il feedback sulle proposte (approvazione, rifiuto, cambio playlist, correzione tag) può alimentare un **Personalized Music Preference & Ranking Model**. Iniziare con supervised preference learning / pairwise ranking, mantenendo congelati i foundation model e aggiornando il classificatore o ranker downstream. Non chiamare questo approccio RLHF: non è necessario usare reinforcement learning per imparare da preferenze esplicite.

## 4. Valutazione sperimentale

Prima di integrare questi componenti nel flusso principale:
1. creare un piccolo dataset rappresentativo delle playlist e dei casi ambigui dell'utente;
2. raccogliere etichette per playlist-destinazione, sottogenere, carattere musicale ed emozioni;
3. confrontare metadata-only, Essentia/EffNet, MERT, MuQ e le rispettive fusioni;
4. valutare separatamente classificazione, ranking personalizzato e descrittori temporali;
5. misurare qualità, calibrazione della confidenza, latenza, memoria e costo operativo;
6. fare ablation per eliminare i componenti che non aggiungono valore.

Usare split per artista o per brano quando opportuno, evitando che versioni dello stesso brano finiscano sia nel training sia nel test. La valutazione finale deve includere una revisione umana delle proposte, coerente con il principio human-in-the-loop del progetto.

## 5. Vincoli operativi e licenze

- La Spotify Web API non deve essere trattata come sorgente di waveform scaricabile per l'analisi. Il modulo audio lavora su file locali che l'utente possiede o è autorizzato a elaborare.
- Tenere separati identificativi e metadati Spotify dagli asset audio locali; non automatizzare il reperimento di registrazioni protette da servizi terzi.
- Verificare le licenze dei pesi prima di qualsiasi distribuzione o uso commerciale. I repository dei modelli indicano condizioni **CC-BY-NC 4.0** per i pesi MuQ/MuQ-MuLan; la model card di MERT-v2-FullSong indica anch'essa **CC-BY-NC 4.0**. Il codice e i pesi possono avere licenze differenti.
- Documentare versioni, sample rate, preprocessing, checkpoint e parametri di inferenza per rendere riproducibili i risultati.

## 6. Priorità proposta

| Priorità | Componente | Decisione |
|---|---|---|
| P1 | Essentia + Discogs-EffNet | Baseline audio e feature interpretabili |
| P1 | MERT-v2-FullSong | Prima rappresentazione generalista da valutare |
| P1 | MuQ | Benchmark complementare a MERT |
| P1 | Ensemble MuQ + MERT | Esperimento, non requisito architetturale |
| P2 | Profilo multidimensionale del carattere emotivo | Aggiungere dopo la baseline, con validazione umana |
| P2 | Analisi temporale | Iniziare da feature a finestre e segmentazione; validare drop/build-up |
| P2 | Preference learning / pairwise ranking | Personalizzare le assegnazioni dai feedback |
| P3 | Modello audio-testo (CLAP o alternativa) | Mantenere separato e confrontare con benchmark |

## Riferimenti tecnici

- [MuQ: repository ufficiale](https://github.com/tencent-ailab/MuQ)
- [MuQ: paper](https://arxiv.org/abs/2501.01108)
- [MuQ checkpoint](https://huggingface.co/OpenMuQ/MuQ-large-msd-iter)
- [MuQ-MuLan checkpoint](https://huggingface.co/OpenMuQ/MuQ-MuLan-large)
- [MERT-v2-FullSong model card](https://huggingface.co/m-a-p/MERT-v2-FullSong)
- [Essentia: modelli e classificatori](https://essentia.upf.edu/models.html)
