#!/usr/bin/env sh
# Download the audio models into $CURATOR_MODELS_DIR (default .models). Idempotent.
#   fetch_models.sh            Essentia EffNet + heads (23 MB) and CLAP (2.35 GB → 764 MB slim)
#   fetch_models.sh --no-clap  Essentia only (CI)
set -eu
DIR="${CURATOR_MODELS_DIR:-.models}"
PY="${PYTHON:-python3}"
mkdir -p "$DIR/essentia" "$DIR/laion"
base=https://essentia.upf.edu/models
get() { [ -s "$2" ] || curl -fsSL --retry 3 -o "$2.part" "$1" && { [ -s "$2" ] || mv "$2.part" "$2"; }; }
for ext in pb json; do
  get "$base/feature-extractors/discogs-effnet/discogs-effnet-bs64-1.$ext" "$DIR/essentia/discogs-effnet-bs64-1.$ext"
  for head in genre_discogs400 danceability voice_instrumental mood_happy mood_sad mood_relaxed mood_aggressive mood_party; do
    get "$base/classification-heads/$head/$head-discogs-effnet-1.$ext" "$DIR/essentia/$head-discogs-effnet-1.$ext"
  done
done
[ "${1:-}" = "--no-clap" ] && exit 0
slim="$DIR/laion/clap-music-slim.pt"
if [ ! -s "$slim" ]; then
  full="$DIR/laion/music_audioset_epoch_15_esc_90.14.pt"
  get https://huggingface.co/lukewys/laion_clap/resolve/main/music_audioset_epoch_15_esc_90.14.pt "$full"
  "$PY" "$(dirname "$0")/slim_clap.py" "$full" "$slim"
  rm -f "$full"
fi
