# Specifiche di Autenticazione Spotify: Pattern PKCE Unificato

Documento di specifica per il modulo di autenticazione Spotify di **Spotify Curator**, ricavato e unificato a partire dall'analisi dell'implementazione di riferimento presente nel repository pubblico `cookkie03/syncer` (`spotify-backup/auth_helper.py`).

---

## 1. Principi e Obiettivi di Sicurezza

1. **OAuth 2.0 con PKCE (RFC 7636)**:
   - Elimina la necessità di memorizzare un `CLIENT_SECRET` lato server o client.
   - Resiste all'intercettazione del codice di autorizzazione (*Authorization Code Interception Attack*).
   - Richiede unicamente il `SPOTIFY_CLIENT_ID` registrato nella Spotify Developer Dashboard.
2. **Ambiente Multi-Deployment**:
   - Funzionamento nativo sia in ambiente **Web/GUI** (accesso tramite browser e reverse proxy Tailscale), sia in ambiente **Headless / Server** (accesso via terminale/SSH o container Docker senza browser locale).
3. **Persistenza Portabile e Rinnovo Trasparente**:
   - Storage locale protetto (SQLite + cache crittografata/protetta con permessi `0600`).
   - Meccanismo di auto-refresh automatico prima della scadenza dell'access token (validità standard Spotify: 3600 secondi).

---

## 2. Analisi dell'Implementazione di Riferimento (`cookkie03/syncer`)

Dall'analisi di `cookkie03/syncer/spotify-backup/auth_helper.py`, emergono i seguenti pattern cardine:

1. **Generazione dei Parametri PKCE**:
   - `code_verifier`: stringa pseudocasuale sicura a 128 caratteri ottenuta con `secrets.token_urlsafe(128)[:128]`.
   - `code_challenge`: calcolo dell'hash crittografico SHA-256 su ASCII bytes del `code_verifier`, codifica in base64 URL-safe e rimozione del padding `=` (`base64.urlsafe_b64encode(digest).rstrip(b'=').decode('ascii')`).
   - `state`: token casuale `secrets.token_urlsafe(24)` per la validazione CSRF.
2. **Supporto al Flusso Manuale in Due Passi (Headless / Two-Step Flow)**:
   - Se l'ambiente non dispone di browser (`--manual` o variabile d'ambiente `SPOTIFY_AUTH_OPEN_BROWSER=0`), il sistema stampa nel terminale l'URL completo di autorizzazione:
     `https://accounts.spotify.com/authorize?client_id=...&response_type=code&redirect_uri=...&code_challenge=...&state=...`
   - L'utente apre il link sul proprio smartphone o computer personale.
   - Al completamento, Spotify reindirizza il browser a un URL del tipo:
     `http://127.0.0.1:9000/callback?code=AQ...&state=...`
   - Anche se il browser locale dell'utente visualizza un errore di connessione (perché la porta 9000 non è raggiungibile da remoto), l'utente copia l'intero URL dalla barra degli indirizzi e lo incolla nel prompt del terminale.
   - La funzione `extract_callback_params` estrae con tolleranza `code`, `error` e `state` ed esegue lo scambio del token con le API di Spotify.
3. **Scambio del Token e Persistenza**:
   - Richiesta HTTP `POST https://accounts.spotify.com/api/token` con payload form-urlencoded:
     - `client_id`
     - `grant_type: "authorization_code"`
     - `code`
     - `redirect_uri`
     - `code_verifier`
   - Salvataggio atomico del JSON risultante nel file `.cache` (con scrittura prima su `.cache.tmp`, `chmod 0600` e sostituzione atomica `replace()`).

---

## 3. Implementazione Unificata in Spotify Curator

In Spotify Curator il flusso è integrato sia all'interno dell'applicazione FastAPI (per uso web ordinario), sia come script/endpoint dedicato per la configurazione iniziale da terminale.

### 3.1 Scope OAuth Richiesti
Per abilitare sia la lettura approfondita dell'inventario che la scrittura nelle playlist e nella libreria personale:

```python
SPOTIFY_SCOPES = [
    # Lettura e gestione libreria
    "user-library-read",
    "user-library-modify",
    # Lettura e modifica playlist personali e collaborative
    "playlist-read-private",
    "playlist-read-collaborative",
    "playlist-modify-public",
    "playlist-modify-private",
    # Identità e contesto utente
    "user-read-private",
    "user-read-email",
    "user-read-recently-played",
    "user-top-read",
]
```

### 3.2 Flussi di Autenticazione Supportati

#### A. Flusso Web (FastAPI Endpoints)
1. `GET /auth/login`:
   - Calcola `code_verifier` e `code_challenge`.
   - Salva verifier e state nella sessione crittografata con `itsdangerous`.
   - Esegue il redirect a `https://accounts.spotify.com/authorize`.
2. `GET /auth/callback`:
   - Valida che il parametro `state` coincida con quello salvato nella sessione.
   - Invia la richiesta di scambio a Spotify includendo il `code_verifier`.
   - Richiede le informazioni del profilo utente (`GET https://api.spotify.com/v1/me`).
   - Salva o aggiorna l'utente nella tabella `spotify_users` di SQLite.
   - Memorizza lo `spotify_id` nella sessione dell'utente e reindirizza alla home della web app.

#### B. Flusso Headless / Manual Paste (Per Docker e macchine remote)
Disponibile sia tramite endpoint API sia tramite script CLI `backend/scripts/auth_cli.py`:
1. `POST /auth/manual/start`:
   - Restituisce l'`auth_url` da aprire nel browser e un `session_token` temporaneo.
2. `POST /auth/manual/complete`:
   - Accetta `{ session_token: "...", callback_url_or_code: "..." }`.
   - Estrae ed esegue lo scambio token memorizzando le credenziali.

### 3.3 Gestione del Ciclo di Vita del Token (Auto-Refresh)
Tutte le chiamate a Spotify passano dal metodo centralizzato `spotify_request`:

```python
def user_token(user: sqlite3.Row) -> str:
    """Verifica e rinnova il token se mancano meno di 120 secondi alla scadenza."""
    expires_at = datetime.fromisoformat(user["expires_at"])
    if expires_at <= datetime.now(timezone.utc) + timedelta(seconds=120):
        data = urllib.parse.urlencode({
            "client_id": SPOTIFY_CLIENT_ID,
            "grant_type": "refresh_token",
            "refresh_token": user["refresh_token"],
        }).encode("utf-8")
        req = urllib.request.Request(
            "https://accounts.spotify.com/api/token",
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        with urllib.request.urlopen(req, timeout=15) as res:
            payload = json.loads(res.read())
        
        new_access_token = payload["access_token"]
        new_expires_at = (datetime.now(timezone.utc) + timedelta(seconds=payload.get("expires_in", 3600))).isoformat()
        new_refresh = payload.get("refresh_token", user["refresh_token"])
        
        with closing(connection()) as db:
            db.execute(
                "UPDATE spotify_users SET access_token=?, refresh_token=?, expires_at=?, updated_at=? WHERE spotify_id=?",
                (new_access_token, new_refresh, new_expires_at, now(), user["spotify_id"])
            )
            db.commit()
        return new_access_token
    return user["access_token"]
```

### 3.4 Configurazione e Parametri Ambiente
Nel file `.env`:
```bash
SPOTIFY_CLIENT_ID=il_tuo_client_id_spotify
# Redirect URI: configurata identica nella Spotify Developer Dashboard
# Esempio locale: http://127.0.0.1:8000/auth/callback
# Esempio Tailscale: https://curator.your-tailnet.ts.net/auth/callback
SPOTIFY_REDIRECT_URI=http://127.0.0.1:8000/auth/callback
```
