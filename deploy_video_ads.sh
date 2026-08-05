#!/usr/bin/env bash
#
# deploy_video_ads.sh — Déploie patch_video_ads.py dans le serveur meta-mcp du VPS.
#
# À lancer depuis une machine ayant l'accès SSH au VPS (PC Windows via Git Bash,
# ou toute machine Linux/macOS). Une session Claude Code *locale* peut aussi
# l'exécuter (utiliser alors --page-id pour éviter le prompt interactif).
#
# Étapes automatisées :
#   1. SSH sur le VPS, localisation du dossier du projet meta-mcp
#   2. Sauvegarde horodatée de main.py
#   3. Vérification de PAGE_ID dans .env (prompt ou --page-id si absent)
#   4. Suppression des doublons du patch (import os/time/requests,
#      GRAPH/TOKEN/AD_ACCOUNT_ID) déjà présents dans main.py
#   5. Insertion du patch avant `if __name__` / `mcp.run(` (donc parmi les @mcp.tool())
#   6. docker compose up -d --build
#   7. docker logs --tail 50 meta-mcp + détection de crash (état, redémarrages, traceback)
#   8. En cas de crash : restauration de la sauvegarde, rebuild, affichage de l'erreur
#
# Usage :
#   ./deploy_video_ads.sh [chemin/patch_video_ads.py] [options]
#
#   Sans argument, cherche ./patch_video_ads.py à côté du script.
#
# Options :
#   --vps-path /chemin    Le patch est déjà sur le VPS à ce chemin (pas de scp)
#   --page-id 123456789   Valeur PAGE_ID à ajouter au .env si elle en est absente
#   --force               Réinsérer même si la fonction du patch existe déjà dans main.py
#   -h, --help            Affiche cette aide
#
set -uo pipefail

VPS="${VPS:-root@82.29.168.37}"
CONTAINER="meta-mcp"
SSH_OPTS=(-o ConnectTimeout=15 -o StrictHostKeyChecking=accept-new)

usage() { sed -n '2,33p' "$0" | sed 's/^# \{0,1\}//'; }

PATCH_LOCAL=""
PATCH_VPS=""
PAGE_ID_ARG=""
FORCE=0
while [ $# -gt 0 ]; do
  case "$1" in
    --vps-path) PATCH_VPS="${2:?--vps-path requiert un chemin}"; shift 2 ;;
    --page-id)  PAGE_ID_ARG="${2:?--page-id requiert une valeur}"; shift 2 ;;
    --force)    FORCE=1; shift ;;
    -h|--help)  usage; exit 0 ;;
    -*)         echo "Option inconnue : $1"; usage; exit 1 ;;
    *)          PATCH_LOCAL="$1"; shift ;;
  esac
done

if ! command -v ssh >/dev/null 2>&1; then
  echo "ERREUR : ssh introuvable. Sous Windows, lancer ce script depuis Git Bash (ssh inclus)."
  exit 1
fi

if [ -z "$PATCH_VPS" ]; then
  [ -z "$PATCH_LOCAL" ] && PATCH_LOCAL="$(dirname "$0")/patch_video_ads.py"
  if [ ! -f "$PATCH_LOCAL" ]; then
    echo "ERREUR : patch introuvable : $PATCH_LOCAL"
    echo "Indiquer son chemin : ./deploy_video_ads.sh /chemin/vers/patch_video_ads.py"
    echo "S'il est déjà sur le VPS : ./deploy_video_ads.sh --vps-path /chemin/sur/vps"
    exit 1
  fi
fi

echo "== Connexion au VPS ($VPS) =="
if ! ssh "${SSH_OPTS[@]}" "$VPS" 'echo "SSH OK : $(hostname)"'; then
  echo "ERREUR : connexion SSH impossible vers $VPS (clé/mot de passe/réseau)."
  exit 1
fi

# ---------------------------------------------------------------- étape 1 + 3
echo "== Localisation du projet meta-mcp et vérification de PAGE_ID =="
PROBE_OUT=$(ssh "${SSH_OPTS[@]}" "$VPS" bash -s <<'EOSPROBE'
PROJECT_DIR=$(docker inspect meta-mcp --format '{{ index .Config.Labels "com.docker.compose.project.working_dir" }}' 2>/dev/null)
[ "$PROJECT_DIR" = "<no value>" ] && PROJECT_DIR=""
if [ -z "$PROJECT_DIR" ] || [ ! -f "$PROJECT_DIR/main.py" ]; then
  CANDIDATE=$(grep -rslE --include='*compose*.yml' --include='*compose*.yaml' 'meta-mcp' /opt /root /srv /home 2>/dev/null | head -1)
  [ -n "$CANDIDATE" ] && PROJECT_DIR=$(dirname "$CANDIDATE")
fi
if [ -z "$PROJECT_DIR" ] || [ ! -f "$PROJECT_DIR/main.py" ]; then
  echo "PROBE_ERR"
  exit 0
fi
PAGEID=0
if [ -f "$PROJECT_DIR/.env" ] && grep -qE '^PAGE_ID=.+' "$PROJECT_DIR/.env"; then
  PAGEID=1
fi
echo "PROBE_DIR=$PROJECT_DIR"
echo "PROBE_PAGEID=$PAGEID"
EOSPROBE
)
if echo "$PROBE_OUT" | grep -q '^PROBE_ERR'; then
  echo "ERREUR : projet meta-mcp introuvable sur le VPS (ni via docker inspect, ni via les fichiers compose)."
  exit 2
fi
PROJECT_DIR=$(echo "$PROBE_OUT" | sed -n 's/^PROBE_DIR=//p')
PAGEID_PRESENT=$(echo "$PROBE_OUT" | sed -n 's/^PROBE_PAGEID=//p')
echo "Projet : $PROJECT_DIR"

PAGE_ID_NEW=""
if [ "$PAGEID_PRESENT" != "1" ]; then
  echo "PAGE_ID est ABSENT du .env du VPS."
  if [ -n "$PAGE_ID_ARG" ]; then
    PAGE_ID_NEW="$PAGE_ID_ARG"
  elif [ -t 0 ]; then
    while true; do
      read -rp "Entrer le PAGE_ID de la page Facebook (numérique, vide = annuler) : " PAGE_ID_NEW
      [ -z "$PAGE_ID_NEW" ] && { echo "Annulé : PAGE_ID requis (étape 3)."; exit 3; }
      case "$PAGE_ID_NEW" in
        *[!0-9]*) echo "Le PAGE_ID doit être numérique." ;;
        *) break ;;
      esac
    done
  else
    echo "ERREUR : PAGE_ID manquant et pas de terminal interactif — relancer avec --page-id <valeur>."
    exit 3
  fi
  case "$PAGE_ID_NEW" in
    *[!0-9]*) echo "ERREUR : PAGE_ID non numérique : $PAGE_ID_NEW"; exit 3 ;;
  esac
else
  echo "PAGE_ID déjà présent dans .env — rien à faire."
fi

# ------------------------------------------------------------------- transfert
if [ -z "$PATCH_VPS" ]; then
  PATCH_REMOTE="/tmp/patch_video_ads_upload.py"
  echo "== Envoi du patch sur le VPS =="
  if ! scp "${SSH_OPTS[@]}" "$PATCH_LOCAL" "$VPS:$PATCH_REMOTE"; then
    echo "ERREUR : échec du transfert scp."
    exit 1
  fi
else
  PATCH_REMOTE="$PATCH_VPS"
fi

# -------------------------------------------------------------- étapes 2, 4-8
echo "== Déploiement sur le VPS =="
ssh "${SSH_OPTS[@]}" "$VPS" \
  "PROJECT_DIR=$(printf %q "$PROJECT_DIR") PATCH_REMOTE=$(printf %q "$PATCH_REMOTE") PAGE_ID_NEW=$(printf %q "$PAGE_ID_NEW") FORCE=$FORCE bash -s" <<'EOSDEPLOY'
set -u
cd "$PROJECT_DIR" || { echo "ERREUR : cd $PROJECT_DIR impossible"; exit 2; }
[ -f "$PATCH_REMOTE" ] || { echo "ERREUR : patch introuvable sur le VPS : $PATCH_REMOTE"; exit 2; }

if docker compose version >/dev/null 2>&1; then DC="docker compose"; else DC="docker-compose"; fi

# --- étape 2 : sauvegarde -----------------------------------------------------
BACKUP="main.py.bak_$(date +%Y%m%d_%H%M%S)"
cp -p main.py "$BACKUP" || { echo "ERREUR : sauvegarde impossible"; exit 2; }
echo "Sauvegarde : $PROJECT_DIR/$BACKUP"

# --- étape 3 (suite) : ajout de PAGE_ID si fourni -----------------------------
if [ -n "$PAGE_ID_NEW" ]; then
  printf '\nPAGE_ID=%s\n' "$PAGE_ID_NEW" >> .env
  echo "PAGE_ID ajouté à $PROJECT_DIR/.env"
fi
CFILE=$(ls docker-compose.yml docker-compose.yaml compose.yml compose.yaml 2>/dev/null | head -1)
if [ -n "$CFILE" ] && ! grep -qE 'env_file|PAGE_ID' "$CFILE"; then
  echo "AVERTISSEMENT : $CFILE ne référence ni env_file ni PAGE_ID — vérifier que le conteneur reçoit bien les variables du .env"
fi

# --- étape 4 : dédoublonnage du patch ----------------------------------------
MODS=$(grep -E '^import[ \t]' main.py | sed 's/^import[ \t]*//; s/#.*$//' | tr ',' '\n' | tr -d ' \t')
so=0; st=0; sr=0; sg=0; sk=0; sa=0
echo "$MODS" | grep -qx os        && so=1
echo "$MODS" | grep -qx time      && st=1
echo "$MODS" | grep -qx requests  && sr=1
grep -qE '^GRAPH[ \t]*='          main.py && sg=1
grep -qE '^TOKEN[ \t]*='          main.py && sk=1
grep -qE '^AD_ACCOUNT_ID[ \t]*='  main.py && sa=1

PATCH_CLEAN=$(mktemp /tmp/patch_clean.XXXXXX)
awk -v so=$so -v st=$st -v sr=$sr -v sg=$sg -v sk=$sk -v sa=$sa '
  /^import[ \t]+[A-Za-z0-9_ \t,]+$/ {
    line=$0; sub(/^import[ \t]+/, "", line)
    n=split(line, mods, ","); out=""
    for (i=1; i<=n; i++) {
      m=mods[i]; gsub(/[ \t]/, "", m); drop=0
      if (m=="os"       && so) drop=1
      if (m=="time"     && st) drop=1
      if (m=="requests" && sr) drop=1
      if (drop) print "  doublon supprimé du patch : import " m > "/dev/stderr"
      else out = (out=="" ? m : out ", " m)
    }
    if (out != "") print "import " out
    next
  }
  sg && /^GRAPH[ \t]*=/         { print "  doublon supprimé du patch : " $0 > "/dev/stderr"; next }
  sk && /^TOKEN[ \t]*=/         { print "  doublon supprimé du patch : " $0 > "/dev/stderr"; next }
  sa && /^AD_ACCOUNT_ID[ \t]*=/ { print "  doublon supprimé du patch : " $0 > "/dev/stderr"; next }
  { print }
' "$PATCH_REMOTE" > "$PATCH_CLEAN" || { echo "ERREUR : filtrage du patch échoué"; exit 2; }

# garde-fou : patch déjà appliqué ?
TOOLNAME=$(grep -m1 -E '^(async[ \t]+)?def[ \t]+[A-Za-z0-9_]+' "$PATCH_CLEAN" | sed -E 's/^(async[ \t]+)?def[ \t]+([A-Za-z0-9_]+).*/\2/')
if [ -n "$TOOLNAME" ] && grep -qE "def[ \t]+$TOOLNAME[ \t]*\(" main.py; then
  if [ "$FORCE" != "1" ]; then
    echo "ERREUR : def $TOOLNAME( existe déjà dans main.py — patch déjà appliqué ? (--force pour outrepasser)"
    rm -f "$PATCH_CLEAN"; exit 3
  fi
  echo "AVERTISSEMENT : def $TOOLNAME existe déjà, insertion forcée (--force)."
fi

# --- étape 5 : insertion parmi les @mcp.tool() -------------------------------
awk 'FNR==NR { p[++n]=$0; next }
     !done && (/^if __name__/ || /^[ \t]*mcp\.run\(/) {
       print ""; for (i=1; i<=n; i++) print p[i]; print ""; done=1
     }
     { print }
     END { if (!done) { print ""; for (i=1; i<=n; i++) print p[i] } }' \
  "$PATCH_CLEAN" main.py > main.py.new
if [ ! -s main.py.new ]; then
  echo "ERREUR : génération de main.py.new échouée — main.py inchangé"
  rm -f "$PATCH_CLEAN" main.py.new; exit 2
fi
mv main.py.new main.py
rm -f "$PATCH_CLEAN"
echo "Patch inséré dans main.py (avant if __name__ / mcp.run)."

# vérification de syntaxe avant rebuild, si python3 est présent sur l'hôte
if command -v python3 >/dev/null 2>&1; then
  if ! python3 -c 'import ast,sys; ast.parse(open("main.py").read())' 2>/tmp/pyparse.err; then
    echo "ERREUR de syntaxe Python après insertion :"
    cat /tmp/pyparse.err
    cp -p "$BACKUP" main.py
    echo "main.py restauré depuis $BACKUP — aucun rebuild lancé, le conteneur n'a pas été touché."
    exit 4
  fi
fi

# --- étape 6 : rebuild --------------------------------------------------------
echo "== $DC up -d --build =="
if ! $DC up -d --build; then
  echo "ERREUR : échec du build — restauration de la sauvegarde"
  cp -p "$BACKUP" main.py
  $DC up -d --build
  exit 5
fi

# --- étape 7 : logs + détection de crash -------------------------------------
sleep 6
ST1=$(docker inspect -f '{{.State.Status}}' meta-mcp 2>/dev/null || echo introuvable)
sleep 8
ST2=$(docker inspect -f '{{.State.Status}}' meta-mcp 2>/dev/null || echo introuvable)
RC=$(docker inspect -f '{{.RestartCount}}' meta-mcp 2>/dev/null || echo 99)
LOGS=$(docker logs --tail 50 meta-mcp 2>&1)
echo "== docker logs --tail 50 meta-mcp =="
echo "$LOGS"
echo "== État : $ST1 puis $ST2 — redémarrages : $RC =="

CRASH=0
[ "$ST2" != "running" ] && CRASH=1
[ "$RC" -gt 0 ] 2>/dev/null && CRASH=1
echo "$LOGS" | grep -qiE 'traceback|syntaxerror|importerror|fatal' && CRASH=1

# --- étape 8 : rollback si crash ---------------------------------------------
if [ "$CRASH" = "1" ]; then
  echo ""
  echo "CRASH détecté — restauration de la sauvegarde et rebuild"
  cp -p "$BACKUP" main.py
  $DC up -d --build
  sleep 5
  echo "État après restauration : $(docker inspect -f '{{.State.Status}}' meta-mcp 2>/dev/null || echo introuvable)"
  echo ""
  echo "===== ERREUR À EXAMINER (logs du conteneur patché) ====="
  echo "$LOGS" | grep -iE -B2 -A8 'traceback|error|exception' | head -60
  exit 6
fi

echo ""
echo "OK : déploiement réussi — meta-mcp est '$ST2'. Sauvegarde conservée : $PROJECT_DIR/$BACKUP"
EOSDEPLOY
RET=$?

echo ""
if [ $RET -eq 0 ]; then
  echo "✅ Terminé sans erreur."
else
  echo "❌ Le déploiement a échoué (code $RET) — voir les messages ci-dessus. main.py a été restauré si nécessaire."
fi
exit $RET
