#!/usr/bin/env bash
# Verify the Definition of Done (docs/PRODUCTION_PLAN.md §5) with real commands and record
# every command and its output in docs/eval/go-live-<date>.md. Read-only towards Spotify.
#   scripts/verify-golive.sh            # all checks (needs the container running)
#   SKIP_E2E=1 scripts/verify-golive.sh # skip the slower test suites
set -uo pipefail
cd "$(dirname "$0")/.."
DATE=$(date +%F)
OUT="docs/eval/go-live-$DATE.md"
PY=${PYTHON:-.venv/bin/python}
PY_AUDIO=${PYTHON_AUDIO:-.venv-audio/bin/python}
URL_SERVICE=https://curator.your-tailnet.ts.net
URL_FALLBACK=https://debian.your-tailnet.ts.net:8790
declare -A RESULT

{
  echo "# Go-live — verifica della DoD ($DATE)"
  echo
  echo "Generato da \`scripts/verify-golive.sh\` su \`$(hostname)\`, commit \`$(git rev-parse --short HEAD)\` (branch \`$(git branch --show-current)\`)."
  echo "Ogni sezione riporta il comando eseguito e il suo output reale (troncato dove indicato)."
  echo
} > "$OUT"

section() { printf '\n## %s\n\n' "$1" >> "$OUT"; }
note() { printf '%s\n\n' "$1" >> "$OUT"; }
run() {  # run "<shell command>" [tail-lines]
  local cmd=$1 lines=${2:-60} out rc
  out=$(bash -c "$cmd" 2>&1); rc=$?
  { printf '```console\n$ %s\n' "$cmd"
    printf '%s\n' "$out" | tail -n "$lines"
    printf '[exit %s]\n```\n\n' "$rc"; } >> "$OUT"
  return $rc
}
verdict() { RESULT[$1]=$2; printf '**Esito: %s**\n' "$2" >> "$OUT"; }

# 1 ------------------------------------------------------------------------------------------
section "1. Test, lint, build, e2e, CI"
ok=PASS
run "$PY -m ruff check backend tests" 5 || ok=FAIL
run "$PY -m pytest -q -p no:warnings --cov=backend/app --cov-report=term | grep -E 'backend/app/(sync|matching|auth|spotify_client|apply)\\.py|backend/app/audio/|TOTAL|passed|failed'" 30 || ok=FAIL
if [ -x "$PY_AUDIO" ]; then
  note "Modulo audio con lo stack reale (Essentia, CLAP) — la soglia dell'80% vale per il pacchetto \`audio\` nel suo insieme:"
  run "TF_CPP_MIN_LOG_LEVEL=3 $PY_AUDIO -m pytest tests/test_audio.py -q -p no:warnings --cov=backend/app/audio --cov-report=term | grep -E 'audio/|TOTAL|passed|failed'" 15 || ok=FAIL
fi
run "npm run build 2>&1 | tail -3" 5 || ok=FAIL
if [ -z "${SKIP_E2E:-}" ]; then run "npx playwright test --reporter=line 2>&1 | tail -6" 8 || ok=FAIL; fi
run "gh run list --branch prod/v1 --limit 1 --json headSha,conclusion,status,displayTitle --jq '.[0]'" 5
ci=$(gh run list --branch prod/v1 --limit 1 --json conclusion --jq '.[0].conclusion' 2>/dev/null)
[ "$ci" = "success" ] || ok="$ok (CI: ${ci:-sconosciuto})"
verdict 1 "$ok"

# 2 ------------------------------------------------------------------------------------------
section "2. Container su debian, health, porte"
ok=PASS
run "docker inspect --format 'name={{.Name}} restart={{.HostConfig.RestartPolicy.Name}} health={{.State.Health.Status}} readonly={{.HostConfig.ReadonlyRootfs}} mem={{.HostConfig.Memory}} user={{.Config.User}}' spotify-curator" 3 || ok=FAIL
docker inspect --format '{{.HostConfig.RestartPolicy.Name}} {{.State.Health.Status}}' spotify-curator 2>/dev/null | grep -q '^unless-stopped healthy$' || ok=FAIL
run "docker port spotify-curator" 5
run "ss -ltn | awk 'NR==1 || /:8090 |:8790 /'" 10
if ss -ltn | awk '{print $4}' | grep -E ':8090$' | grep -vq '^127\.0\.0\.1:8090$'; then ok=FAIL; note "Porta 8090 esposta fuori dal loopback."; fi
verdict 2 "$ok"

# 3 ------------------------------------------------------------------------------------------
section "3. HTTPS dalla tailnet, niente Funnel"
ok=FAIL
for url in "$URL_SERVICE" "$URL_FALLBACK"; do
  if run "curl -sS -o /dev/null -w '%{http_code} %{url_effective}\\n' --max-time 10 $url/api/health" 3; then
    code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$url/api/health")
    if [ "$code" = 200 ]; then ok="PASS ($url)"; break; fi
  fi
done
run "tailscale serve status 2>&1 | grep -B1 -A1 -E 'curator|:8790' || echo 'nessuna voce curator/8790'" 10
run "tailscale funnel status 2>&1 | grep -iE 'curator|8790' ; tailscale funnel status 2>&1 | grep -iE 'curator|8790' | grep -qi 'funnel on' && echo 'ATTENZIONE: Curator in Funnel' || echo 'Funnel: Curator non esposto (solo tailnet)'" 6
tailscale funnel status 2>/dev/null | grep -iE 'curator|8790' | grep -qi 'funnel on' && ok=FAIL
verdict 3 "$ok"

# 4 ------------------------------------------------------------------------------------------
section "4. Scheduler: sync ogni 30 min, worker audio, proposte"
run "curl -s http://127.0.0.1:8090/api/health | python3 -m json.tool" 40
run "docker exec spotify-curator python -c \"import sqlite3; c=sqlite3.connect('/app/data/curator.db'); print('users', c.execute('select count(*) from spotify_users').fetchone()[0]); print('sync_runs', c.execute('select status, count(*) from sync_runs group by status').fetchall()); print('audio_runs', c.execute('select status, count(*), max(peak_rss_mb) from audio_analysis_runs group by status').fetchall()); print('proposals', c.execute('select status, count(*) from proposals group by status').fetchall())\"" 10
users=$(docker exec spotify-curator python -c "import sqlite3; print(sqlite3.connect('/app/data/curator.db').execute('select count(*) from spotify_users').fetchone()[0])" 2>/dev/null || echo 0)
runs=$(docker exec spotify-curator python -c "import sqlite3; print(sqlite3.connect('/app/data/curator.db').execute(\"select count(*) from sync_runs where status='completed'\").fetchone()[0])" 2>/dev/null || echo 0)
run "docker logs spotify-curator 2>&1 | grep -E '\"job\"' | tail -8" 10
note "Sul fake lo stesso ciclo (sync → accodamento audio → worker → rigenerazione delle proposte) è coperto da \`tests/test_scheduler.py\`, \`tests/test_audio.py\` e dall'e2e."
run "docker exec spotify-curator python -c \"import sqlite3; c=sqlite3.connect('/app/data/curator.db'); r=c.execute(\\\"select peak_rss_mb from audio_analysis_runs where status='analyzed' and peak_rss_mb is not null order by updated_at desc limit 20\\\").fetchall(); print('picco RSS ultimi', len(r), 'job:', max(x[0] for x in r) if r else None, 'MB')\"" 3
peak=$(docker exec spotify-curator python -c "import sqlite3; r=sqlite3.connect('/app/data/curator.db').execute(\"select max(p) from (select peak_rss_mb p from audio_analysis_runs where status='analyzed' and peak_rss_mb is not null order by updated_at desc limit 20)\").fetchone()[0]; print(int(r or 0))" 2>/dev/null || echo 0)
last=$(docker exec spotify-curator python -c "import sqlite3; print(sqlite3.connect('/app/data/curator.db').execute('select status from sync_runs order by started_at desc limit 1').fetchone()[0])" 2>/dev/null || echo none)
if [ "$users" -gt 0 ] && [ "$runs" -gt 0 ] && [ "$peak" -gt 0 ] && [ "$peak" -lt 2048 ] && [ "$last" = completed ]; then verdict 4 PASS
elif [ "$users" -gt 0 ]; then verdict 4 "FAIL (picco RSS ${peak} MB, ultimo sync: ${last})"; else verdict 4 "IN ATTESA DI H2 (account collegati: $users, sync completati: $runs)"; fi

# 5 ------------------------------------------------------------------------------------------
section "5. Zero storage"
ok=PASS
run "$PY -m pytest tests/test_audio.py -q -p no:warnings -k zero_storage -v | grep -E 'zero_storage|passed|failed'" 5 || ok=FAIL
[ -x "$PY_AUDIO" ] && { run "TF_CPP_MIN_LOG_LEVEL=3 $PY_AUDIO -m pytest tests/test_audio.py -q -p no:warnings -k zero_storage -v | grep -E 'zero_storage|passed|failed'" 5 || ok=FAIL; }
run "docker exec spotify-curator sh -c 'find /app/data /tmp -type f \\( -iname \"*.wav\" -o -iname \"*.mp3\" -o -iname \"*.m4a\" -o -iname \"*.webm\" -o -iname \"*.opus\" -o -iname \"*.flac\" -o -iname \"*.ogg\" \\) | wc -l'" 3
verdict 5 "$ok"

# 6 ------------------------------------------------------------------------------------------
section "6. Matching leave-one-out"
ok=PASS
run "$PY backend/scripts/eval_matching.py --out /tmp/curator-eval-check" 3 || ok=FAIL
run "ls docs/eval/matching-*.md && grep -E 'top-1|top-3|Gate|sintetico' docs/eval/matching-*.md | head -8" 12
# Once OAuth is in (H2) the newest real-library report decides; the synthetic one only counts before that.
real=$(ls docs/eval/matching-real-*.md 2>/dev/null | sort | tail -1)
if [ -n "$real" ]; then
  run "grep -E 'top-1|top-3|tracce|Gate' $real | head -6" 12
  if grep -q '^\*\*Gate superato' "$real"; then ok="$ok (dati reali: $(basename "$real"))"
  elif [ "$ok" = PASS ]; then ok="APERTO — gate non raggiunto sui dati reali ($(basename "$real")), fallback D035"; fi
else
  grep -q 'Gate superato' docs/eval/matching-*.md || ok=FAIL
  grep -q 'sintetico' docs/eval/matching-*.md && ok="$ok (dataset sintetico, da confermare su dati reali dopo H2)"
fi
verdict 6 "$ok"

# 7 ------------------------------------------------------------------------------------------
section "7. Board e Libreria da tastiera, screenshot, console"
ok=PASS
run "grep -nE \"^test\\(\" e2e/*.spec.js" 12
run "ls -la docs/ui/*-1440.png docs/ui/*-390.png" 10 || ok=FAIL
note "Le asserzioni sui tasti 1–9, Spazio, Invio, X, frecce e U sono in \`e2e/curation.spec.js\`; ogni test fallisce se la console registra errori (\`afterEach\`). Esito dell'e2e nella sezione 1."
verdict 7 "$ok"

# 8 ------------------------------------------------------------------------------------------
section "8. Apply end-to-end sul fake, con conflitti"
ok=PASS
run "$PY -m pytest tests/test_apply.py -q -p no:warnings -v | grep -E 'PASSED|FAILED|passed|failed'" 25 || ok=FAIL
note "L'e2e \`board: apply approved proposals against the fake, with a conflict\` applica tre proposte dalla UI, con una già presente nella Target (conflitto ALREADY_IN_TARGET → saltata)."
verdict 8 "$ok"

# 9 ------------------------------------------------------------------------------------------
section "9. Backup giornaliero con rotazione e restore"
ok=PASS
run "$PY -m pytest tests/test_backup.py -q -p no:warnings -v | grep -E 'PASSED|FAILED|passed|failed'" 6 || ok=FAIL
run "docker exec spotify-curator python -c \"from backend.app import backup; from backend.app.config import load_settings; s=load_settings(); p=backup.backup(s.db_path, s.backup_dir); print('backup', p.name, p.stat().st_size, 'byte'); print('rotazione', sorted(x.name for x in s.backup_dir.glob('*.db')))\"" 6 || ok=FAIL
run "docker exec spotify-curator python -c \"import shutil, sqlite3, tempfile, pathlib; from backend.app import backup; from backend.app.config import load_settings; s=load_settings(); src=backup.latest(s.backup_dir); d=pathlib.Path(tempfile.mkdtemp()); t=d/'restored.db'; backup.restore(src, t); c=sqlite3.connect(t); print('restore ok', src.name, 'integrity', c.execute('pragma integrity_check').fetchone()[0], 'user_version', c.execute('pragma user_version').fetchone()[0], 'tables', c.execute(\\\"select count(*) from sqlite_master where type='table'\\\").fetchone()[0]); shutil.rmtree(d)\"" 4 || ok=FAIL
run "curl -s http://127.0.0.1:8090/api/health | python3 -c 'import json,sys; print(json.load(sys.stdin)[\"scheduler\"])'" 4
verdict 9 "$ok"

# 10 -----------------------------------------------------------------------------------------
section "10. Documentazione allineata"
ok=PASS
run "grep -c 'WIP' docs/SCHEMA.md; grep -m1 'STATO' docs/SCHEMA.md" 3
grep -q 'WIP' docs/SCHEMA.md && ok=FAIL
run "for v in \$(grep -rhoE 'getenv\\(\"[A-Z_]+\"' backend/app | sed -E 's/getenv\\(\"//;s/\"//' | sort -u); do grep -q \"\$v\" .env.example && echo \"ok \$v\" || echo \"MANCA \$v\"; done" 20
grep -rhoE 'getenv\("[A-Z_]+"' backend/app | sed -E 's/getenv\("//;s/"//' | sort -u | while read -r v; do grep -q "$v" .env.example || exit 1; done || ok=FAIL
run "grep -nE '^- \\[(x| )\\] M[0-7]' README.md; ls docs/DEPLOYMENT.md docs/SCHEMA.md .env.example" 14
verdict 10 "$ok"

# ---------------------------------------------------------------------------------------------
{
  echo
  echo "## Riepilogo"
  echo
  echo "| # | Punto della DoD | Esito |"
  echo "|---|---|---|"
  names=("" "Test, lint, build, e2e, CI" "Container, health, porte" "HTTPS tailnet, niente Funnel" "Scheduler e tabelle di run"
         "Zero storage" "Matching leave-one-out" "UI da tastiera e screenshot" "Apply end-to-end" "Backup e restore" "Documentazione")
  for i in 1 2 3 4 5 6 7 8 9 10; do echo "| $i | ${names[$i]} | ${RESULT[$i]:-non eseguito} |"; done
} >> "$OUT"
echo "Scritto $OUT"
for i in 1 2 3 4 5 6 7 8 9 10; do echo "$i: ${RESULT[$i]:-?}"; done
