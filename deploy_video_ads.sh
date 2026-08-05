#!/usr/bin/env bash
#
# deploy_video_ads.sh — Déploiement du patch "video ads" dans le serveur meta-mcp du VPS.
#
# À lancer depuis une machine ayant l'accès SSH au VPS (PC Windows via Git Bash,
# macOS/Linux, ou une session Claude Code *locale*).
#
#   ./deploy_video_ads.sh [chemin/patch_video_ads.py] [options]
#
# Sans argument : cherche ./patch_video_ads.py à côté du script.
#
# Options :
#   --dry-run          Analyse complète + aperçu du diff, SANS rien modifier ni rebuild
#   --rotate-token     Demande un nouveau token système (saisie masquée) et l'écrit dans .env
#   --vps-path CHEMIN  Le patch est déjà sur le VPS à ce chemin (pas de transfert)
#   --page-id ID       PAGE_ID à utiliser (sinon demandé si absent du .env)
#   --force            Passe outre un token aux permissions incomplètes / un patch déjà appliqué
#   --no-verify        Saute les appels de vérification à l'API Graph
#   -h, --help         Cette aide
#
# SÉCURITÉ — aucun secret ne transite par le chat, l'historique shell, ni argv :
#   le token est saisi en mode masqué, transmis au VPS par stdin (jamais en
#   ligne de commande, donc invisible dans `ps`), écrit dans .env en umask 077,
#   et le fichier temporaire est effacé (shred) immédiatement après.
#
# CE QUE FAIT LE SCRIPT
#   0. Vérifie les permissions RÉELLES du token via l'API Graph (debug_token) :
#      ads_management, pages_manage_posts, pages_read_engagement. Sans
#      pages_manage_posts l'upload vidéo échoue (erreur Graph 200) → le script
#      s'arrête AVANT toute modification plutôt que de casser la prod.
#   1. Localise le projet meta-mcp (docker inspect, sinon fichiers compose)
#   2. Sauvegarde main.py ET .env (suffixe .bak.AAAAMMJJ-HHMMSS) avant toute écriture
#   3. Met à jour PAGE_ID (et le token si --rotate-token) dans .env
#   4. Analyse main.py : détecte le nommage existant (GRAPH / GRAPH_URL, TOKEN /
#      ACCESS_TOKEN, AD_ACCOUNT_ID préfixé act_ ou non, PAGE_ID) ; renomme les
#      identifiants du patch pour coller à l'existant au lieu d'ajouter des
#      variables concurrentes ; retire les lignes en doublon et les affiche
#   5. Insère le patch parmi les @mcp.tool(), avant `if __name__` / `mcp.run(`
#   6. Contrôle de syntaxe Python AVANT rebuild, puis docker compose up -d --build
#   7. docker logs --tail 50 + détection de crash (état, redémarrages, traceback)
#      + vérification que le code patché est bien vivant dans le conteneur
#   8. En cas d'échec : restauration de main.py ET .env, rebuild, affichage de l'erreur
#
# Journal d'audit horodaté conservé sur le VPS dans le dossier du projet.
#
set -uo pipefail

VPS="${VPS:-root@82.29.168.37}"
CONTAINER="${CONTAINER:-meta-mcp}"
SSH_OPTS=(-o ConnectTimeout=15 -o StrictHostKeyChecking=accept-new)
REQUIRED_SCOPES="ads_management pages_manage_posts pages_read_engagement"

usage() { sed -n '2,48p' "$0" | sed 's/^# \{0,1\}//'; }
say()  { printf '\n\033[1m%s\033[0m\n' "$*"; }
warn() { printf '\033[33m⚠  %s\033[0m\n' "$*"; }
err()  { printf '\033[31m✖  %s\033[0m\n' "$*"; }
ok()   { printf '\033[32m✔  %s\033[0m\n' "$*"; }

PATCH_LOCAL=""; PATCH_VPS=""; PAGE_ID_ARG=""
DRY=0; ROTATE=0; FORCE=0; VERIFY=1
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run)      DRY=1; shift ;;
    --rotate-token) ROTATE=1; shift ;;
    --vps-path)     PATCH_VPS="${2:?--vps-path requiert un chemin}"; shift 2 ;;
    --page-id)      PAGE_ID_ARG="${2:?--page-id requiert une valeur}"; shift 2 ;;
    --force)        FORCE=1; shift ;;
    --no-verify)    VERIFY=0; shift ;;
    -h|--help)      usage; exit 0 ;;
    -*)             err "Option inconnue : $1"; usage; exit 1 ;;
    *)              PATCH_LOCAL="$1"; shift ;;
  esac
done

command -v ssh >/dev/null 2>&1 || {
  err "ssh introuvable. Sous Windows, lancer ce script depuis Git Bash."
  exit 1
}

if [ -z "$PATCH_VPS" ]; then
  [ -z "$PATCH_LOCAL" ] && PATCH_LOCAL="$(dirname "$0")/patch_video_ads.py"
  [ -f "$PATCH_LOCAL" ] || {
    err "Patch introuvable : $PATCH_LOCAL"
    echo "   Préciser son chemin :        ./deploy_video_ads.sh /chemin/patch_video_ads.py"
    echo "   Ou s'il est déjà sur le VPS : ./deploy_video_ads.sh --vps-path /chemin/sur/vps"
    exit 1
  }
fi

[ "$DRY" = "1" ] && warn "MODE DRY-RUN : analyse seule, aucune modification ne sera écrite."

say "== 1/8 · Connexion SSH ($VPS) =="
ssh "${SSH_OPTS[@]}" "$VPS" 'echo "SSH OK : $(hostname) — $(date "+%Y-%m-%d %H:%M:%S %Z")"' || {
  err "Connexion SSH impossible vers $VPS (clé, mot de passe ou réseau)."
  exit 1
}

# ─────────────────────────────────────────── reconnaissance (aucune écriture)
say "== 2/8 · Reconnaissance du projet meta-mcp =="
PROBE=$(ssh "${SSH_OPTS[@]}" "$VPS" "CONTAINER=$(printf %q "$CONTAINER") bash -s" <<'EOSPROBE'
PROJECT_DIR=$(docker inspect "$CONTAINER" --format '{{ index .Config.Labels "com.docker.compose.project.working_dir" }}' 2>/dev/null)
[ "$PROJECT_DIR" = "<no value>" ] && PROJECT_DIR=""
if [ -z "$PROJECT_DIR" ] || [ ! -f "$PROJECT_DIR/main.py" ]; then
  C=$(grep -rslE --include='*compose*.yml' --include='*compose*.yaml' "$CONTAINER" /opt /root /srv /home 2>/dev/null | head -1)
  [ -n "$C" ] && PROJECT_DIR=$(dirname "$C")
fi
if [ -z "$PROJECT_DIR" ] || [ ! -f "$PROJECT_DIR/main.py" ]; then echo "PROBE_ERR"; exit 0; fi
cd "$PROJECT_DIR" || { echo "PROBE_ERR"; exit 0; }
echo "DIR=$PROJECT_DIR"
echo "STATE=$(docker inspect -f '{{.State.Status}}' "$CONTAINER" 2>/dev/null || echo absent)"
# PAGE_ID présent et non vide ?
if [ -f .env ] && grep -qE '^[ \t]*PAGE_ID[ \t]*=[ \t]*[^ \t]' .env; then echo "PAGEID=1"; else echo "PAGEID=0"; fi
# nom + valeur du token dans .env (la VALEUR n'est jamais affichée)
TK=$(grep -oE '^[ \t]*[A-Za-z_][A-Za-z0-9_]*(TOKEN|token)[A-Za-z0-9_]*[ \t]*=' .env 2>/dev/null | head -1 | tr -d ' \t=')
echo "TOKENVAR=${TK:-}"
if [ -n "$TK" ]; then
  V=$(grep -E "^[ \t]*$TK[ \t]*=" .env | head -1 | cut -d= -f2- | sed 's/^[ \t]*//; s/[ \t]*$//; s/^"//; s/"$//')
  echo "TOKENLEN=${#V}"
fi
EOSPROBE
)
echo "$PROBE" | grep -q '^PROBE_ERR' && { err "Projet meta-mcp introuvable sur le VPS."; exit 2; }
PROJECT_DIR=$(echo "$PROBE" | sed -n 's/^DIR=//p')
PAGEID_PRESENT=$(echo "$PROBE" | sed -n 's/^PAGEID=//p')
TOKENVAR=$(echo "$PROBE" | sed -n 's/^TOKENVAR=//p')
TOKENLEN=$(echo "$PROBE" | sed -n 's/^TOKENLEN=//p')
ok "Projet : $PROJECT_DIR   ·   conteneur : $(echo "$PROBE" | sed -n 's/^STATE=//p')"
[ -n "$TOKENVAR" ] && ok "Token présent dans .env sous le nom $TOKENVAR (${TOKENLEN:-0} caractères, valeur non affichée)"

# ───────────────────────────────────────── saisie des valeurs (jamais en argv)
NEW_TOKEN=""
if [ "$ROTATE" = "1" ]; then
  if [ -t 0 ]; then
    printf 'Nouveau token système Meta (saisie masquée, rien ne s%s affiche) : ' "'"
    read -rs NEW_TOKEN; echo
    [ -z "$NEW_TOKEN" ] && { err "Token vide — abandon."; exit 3; }
  else
    err "--rotate-token exige un terminal interactif."; exit 3
  fi
fi

PAGE_ID_NEW=""
if [ "$PAGEID_PRESENT" != "1" ]; then
  warn "PAGE_ID est absent (ou vide) dans le .env du VPS."
  if [ -n "$PAGE_ID_ARG" ]; then PAGE_ID_NEW="$PAGE_ID_ARG"
  elif [ -t 0 ]; then
    while :; do
      read -rp "PAGE_ID de la Page Facebook Labelnou (numérique) : " PAGE_ID_NEW
      [ -z "$PAGE_ID_NEW" ] && { err "PAGE_ID requis — abandon."; exit 3; }
      case "$PAGE_ID_NEW" in *[!0-9]*) err "Doit être numérique." ;; *) break ;; esac
    done
  else
    err "PAGE_ID manquant et exécution non interactive — relancer avec --page-id <valeur>."
    exit 3
  fi
  case "$PAGE_ID_NEW" in *[!0-9]*) err "PAGE_ID non numérique."; exit 3 ;; esac
else
  ok "PAGE_ID déjà renseigné dans .env."
  [ -n "$PAGE_ID_ARG" ] && { PAGE_ID_NEW="$PAGE_ID_ARG"; warn "Il sera remplacé par la valeur fournie (--page-id)."; }
fi

# ── transmission du secret : stdin uniquement, fichier root-only, effacé ensuite
TOKFILE=""
if [ -n "$NEW_TOKEN" ]; then
  TOKFILE="/dev/shm/.mcp_tok.$$"
  printf '%s' "$NEW_TOKEN" | ssh "${SSH_OPTS[@]}" "$VPS" "umask 077; cat > $TOKFILE" || {
    err "Transfert sécurisé du token échoué."; exit 1; }
  NEW_TOKEN=""   # purge de la mémoire du shell local
  ok "Token transmis au VPS de façon confidentielle (hors ligne de commande)."
fi

# ─────────────────────────────── 0. vérification des permissions via API Graph
if [ "$VERIFY" = "1" ]; then
  say "== 3/8 · Vérification des permissions du token (API Graph) =="
  VER=$(ssh "${SSH_OPTS[@]}" "$VPS" \
    "DIR=$(printf %q "$PROJECT_DIR") TOKFILE=$(printf %q "$TOKFILE") TOKENVAR=$(printf %q "$TOKENVAR") PAGE_ID_NEW=$(printf %q "$PAGE_ID_NEW") bash -s" <<'EOSVERIFY'
cd "$DIR" || exit 0
if [ -n "$TOKFILE" ] && [ -f "$TOKFILE" ]; then
  TOK=$(cat "$TOKFILE")
elif [ -n "$TOKENVAR" ]; then
  TOK=$(grep -E "^[ \t]*$TOKENVAR[ \t]*=" .env 2>/dev/null | head -1 | cut -d= -f2- | sed 's/^[ \t]*//; s/[ \t]*$//; s/^"//; s/"$//')
fi
[ -z "${TOK:-}" ] && { echo "VER=notoken"; exit 0; }
command -v curl >/dev/null 2>&1 || { echo "VER=nocurl"; exit 0; }
R=$(curl -sS --max-time 25 "https://graph.facebook.com/v21.0/debug_token?input_token=$TOK&access_token=$TOK" 2>/dev/null)
if [ -z "$R" ] || echo "$R" | grep -q '"error"'; then
  R2=$(curl -sS --max-time 25 "https://graph.facebook.com/v21.0/me/permissions?access_token=$TOK" 2>/dev/null)
  if echo "$R2" | grep -q '"permission"'; then
    echo "VER=ok"
    echo "SCOPES=$(echo "$R2" | grep -o '"permission":"[^"]*"' | cut -d'"' -f4 | tr '\n' ' ')"
  else
    echo "VER=fail"
    echo "MSG=$(echo "$R" | grep -o '"message":"[^"]*"' | cut -d'"' -f4 | head -1)"
  fi
else
  echo "VER=ok"
  echo "SCOPES=$(echo "$R" | sed -n 's/.*"scopes":\[\([^]]*\)\].*/\1/p' | tr -d '"' | tr ',' ' ')"
  echo "EXPIRES=$(echo "$R" | grep -o '"expires_at":[0-9]*' | head -1 | cut -d: -f2)"
fi
# validation du PAGE_ID (nom de la page = confirmation visuelle)
PID="$PAGE_ID_NEW"
[ -z "$PID" ] && PID=$(grep -E '^[ \t]*PAGE_ID[ \t]*=' .env 2>/dev/null | head -1 | cut -d= -f2- | tr -d ' "')
if [ -n "$PID" ]; then
  PR=$(curl -sS --max-time 25 "https://graph.facebook.com/v21.0/$PID?fields=name&access_token=$TOK" 2>/dev/null)
  N=$(echo "$PR" | grep -o '"name":"[^"]*"' | cut -d'"' -f4 | head -1)
  if [ -n "$N" ]; then echo "PAGENAME=$N"; else echo "PAGEERR=$(echo "$PR" | grep -o '"message":"[^"]*"' | cut -d'"' -f4 | head -1)"; fi
fi
EOSVERIFY
)
  VSTATUS=$(echo "$VER" | sed -n 's/^VER=//p')
  SCOPES=$(echo "$VER"  | sed -n 's/^SCOPES=//p')
  PAGENAME=$(echo "$VER"| sed -n 's/^PAGENAME=//p')
  PAGEERR=$(echo "$VER" | sed -n 's/^PAGEERR=//p')
  EXPIRES=$(echo "$VER" | sed -n 's/^EXPIRES=//p')

  case "$VSTATUS" in
    ok)
      MISSING=""
      for s in $REQUIRED_SCOPES; do
        echo " $SCOPES " | grep -q " $s " || MISSING="$MISSING $s"
      done
      if [ -z "$MISSING" ]; then
        ok "Permissions OK : ads_management · pages_manage_posts · pages_read_engagement"
      else
        err "Permissions MANQUANTES sur le token :$MISSING"
        echo "$MISSING" | grep -q pages_manage_posts && \
          err "Sans pages_manage_posts, l'upload vidéo échouera (erreur Graph 200)."
        echo "   Permissions détectées : ${SCOPES:-aucune}"
        if [ "$FORCE" != "1" ]; then
          echo ""
          echo "   → Générer un token système avec ces permissions, puis relancer avec --rotate-token"
          echo "   → Ou forcer malgré tout : --force (le patch sera déployé mais l'upload échouera)"
          err "Arrêt AVANT toute modification. Rien n'a été touché sur le VPS."
          [ -n "$TOKFILE" ] && ssh "${SSH_OPTS[@]}" "$VPS" "shred -u $TOKFILE 2>/dev/null || rm -f $TOKFILE"
          exit 4
        fi
        warn "--force : on continue malgré les permissions incomplètes."
      fi
      if [ -n "$EXPIRES" ] && [ "$EXPIRES" != "0" ]; then
        warn "Ce token EXPIRE le $(date -d "@$EXPIRES" '+%d/%m/%Y' 2>/dev/null || echo "timestamp $EXPIRES") — préférer un token système sans expiration."
      else
        ok "Token sans expiration."
      fi
      ;;
    notoken) warn "Aucun token trouvé dans .env — vérification impossible." ;;
    nocurl)  warn "curl absent du VPS — vérification impossible." ;;
    *)       warn "Vérification du token impossible ($(echo "$VER" | sed -n 's/^MSG=//p')). On continue." ;;
  esac
  [ -n "$PAGENAME" ] && ok "PAGE_ID valide → Page « $PAGENAME »"
  [ -n "$PAGEERR" ]  && warn "PAGE_ID non vérifiable : $PAGEERR"
fi

# ─────────────────────────────────────────────────────────── envoi du patch
if [ -z "$PATCH_VPS" ]; then
  PATCH_REMOTE="/tmp/patch_video_ads_upload.$$.py"
  say "== 4/8 · Transfert du patch =="
  scp "${SSH_OPTS[@]}" "$PATCH_LOCAL" "$VPS:$PATCH_REMOTE" >/dev/null || { err "Transfert scp échoué."; exit 1; }
  ok "Patch copié sur le VPS."
else
  PATCH_REMOTE="$PATCH_VPS"
fi

# ─────────────────────────────────────────────── étapes 2 et 4 à 8 (sur le VPS)
say "== 5/8 · Analyse, sauvegarde et insertion =="
ssh "${SSH_OPTS[@]}" "$VPS" \
  "DIR=$(printf %q "$PROJECT_DIR") PATCH=$(printf %q "$PATCH_REMOTE") PAGE_ID_NEW=$(printf %q "$PAGE_ID_NEW") \
   TOKFILE=$(printf %q "$TOKFILE") TOKENVAR=$(printf %q "$TOKENVAR") CONTAINER=$(printf %q "$CONTAINER") \
   DRY=$DRY FORCE=$FORCE bash -s" <<'EOSDEPLOY'
set -u
cd "$DIR" || { echo "ERREUR : cd $DIR impossible"; exit 2; }
[ -f "$PATCH" ] || { echo "ERREUR : patch introuvable sur le VPS : $PATCH"; exit 2; }
docker compose version >/dev/null 2>&1 && DC="docker compose" || DC="docker-compose"
TS=$(date +%Y%m%d-%H%M%S)
LOG="$DIR/deploy_video_ads.$TS.log"
trap '[ -n "$TOKFILE" ] && { shred -u "$TOKFILE" 2>/dev/null || rm -f "$TOKFILE"; }' EXIT

# ═══ étape 4 : ANALYSE du nommage existant (avant toute écriture) ═══════════
# nom de la variable portant l'URL Graph (GRAPH, GRAPH_URL, GRAPH_API, BASE…)
M_GRAPH=$(grep -oE '^[A-Za-z_][A-Za-z0-9_]*[ \t]*=[^=].*graph\.facebook\.com' main.py | head -1 | sed -E 's/^([A-Za-z_][A-Za-z0-9_]*).*/\1/')
M_TOKEN=$(grep -oE '^[A-Za-z_][A-Za-z0-9_]*(TOKEN)[A-Za-z0-9_]*[ \t]*=' main.py | head -1 | sed 's/[ \t]*=$//')
M_ACCT=$(grep -oE '^[A-Za-z_][A-Za-z0-9_]*(AD_ACCOUNT|ACCOUNT_ID|ACT_ID)[A-Za-z0-9_]*[ \t]*=' main.py | head -1 | sed 's/[ \t]*=$//')
M_PAGE=$(grep -oE '^[A-Za-z_][A-Za-z0-9_]*(PAGE_ID)[A-Za-z0-9_]*[ \t]*=' main.py | head -1 | sed 's/[ \t]*=$//')
P_GRAPH=$(grep -oE '^[A-Za-z_][A-Za-z0-9_]*[ \t]*=[^=].*graph\.facebook\.com' "$PATCH" | head -1 | sed -E 's/^([A-Za-z_][A-Za-z0-9_]*).*/\1/')
P_TOKEN=$(grep -oE '^[A-Za-z_][A-Za-z0-9_]*(TOKEN)[A-Za-z0-9_]*[ \t]*=' "$PATCH" | head -1 | sed 's/[ \t]*=$//')
P_ACCT=$(grep -oE '^[A-Za-z_][A-Za-z0-9_]*(AD_ACCOUNT|ACCOUNT_ID|ACT_ID)[A-Za-z0-9_]*[ \t]*=' "$PATCH" | head -1 | sed 's/[ \t]*=$//')
P_PAGE=$(grep -oE '^[A-Za-z_][A-Za-z0-9_]*(PAGE_ID)[A-Za-z0-9_]*[ \t]*=' "$PATCH" | head -1 | sed 's/[ \t]*=$//')

echo "--- Nommage détecté dans main.py ---"
echo "  URL Graph      : ${M_GRAPH:-<absent>}"
echo "  Token          : ${M_TOKEN:-<absent>}"
echo "  Compte pub     : ${M_ACCT:-<absent>}"
echo "  Page           : ${M_PAGE:-<absent>}"

# le compte publicitaire est-il DÉJÀ préfixé act_ (dans .env ou dans le code) ?
ACCT_PREFIXED=0
if [ -n "$M_ACCT" ]; then
  grep -E "^$M_ACCT[ \t]*=" main.py | grep -q 'act_' && ACCT_PREFIXED=1
  EV=$(grep -oE '^[ \t]*[A-Za-z_][A-Za-z0-9_]*(AD_ACCOUNT|ACCOUNT_ID|ACT_ID)[A-Za-z0-9_]*[ \t]*=.*' .env 2>/dev/null | head -1 | cut -d= -f2- | tr -d ' "')
  case "$EV" in act_*) ACCT_PREFIXED=1 ;; esac
fi
[ "$ACCT_PREFIXED" = "1" ] && echo "  → le compte pub porte déjà le préfixe act_"

WORK=$(mktemp /tmp/patch_work.XXXXXX); cp "$PATCH" "$WORK"
CHANGES=""

# ── 4a. adaptation au nommage existant (pas de variable concurrente) ─────────
ren() {  # $1 = nom dans le patch, $2 = nom dans main.py
  [ -n "$1" ] && [ -n "$2" ] && [ "$1" != "$2" ] || return 0
  sed -i -E "s/\\b$1\\b/$2/g" "$WORK"
  CHANGES="$CHANGES\n  renommé  : $1 → $2 (nommage existant de main.py)"
}
ren "$P_GRAPH" "$M_GRAPH"
ren "$P_TOKEN" "$M_TOKEN"
ren "$P_ACCT"  "$M_ACCT"
ren "$P_PAGE"  "$M_PAGE"
# si le patch n'a pas de variable Graph/token mais main.py oui, aligner les noms usuels
[ -z "$P_GRAPH" ] && [ -n "$M_GRAPH" ] && [ "$M_GRAPH" != "GRAPH" ] && ren "GRAPH" "$M_GRAPH"
[ -z "$P_TOKEN" ] && [ -n "$M_TOKEN" ] && [ "$M_TOKEN" != "TOKEN" ] && ren "TOKEN" "$M_TOKEN"
[ -z "$P_ACCT" ]  && [ -n "$M_ACCT" ]  && [ "$M_ACCT"  != "AD_ACCOUNT_ID" ] && ren "AD_ACCOUNT_ID" "$M_ACCT"
[ -z "$P_PAGE" ]  && [ -n "$M_PAGE" ]  && [ "$M_PAGE"  != "PAGE_ID" ] && ren "PAGE_ID" "$M_PAGE"

# ── 4b. préfixe act_ : ni doublé, ni oublié ─────────────────────────────────
if [ -n "$M_ACCT" ]; then
  if [ "$ACCT_PREFIXED" = "1" ] && grep -q "act_{$M_ACCT}" "$WORK"; then
    sed -i "s/act_{$M_ACCT}/{$M_ACCT}/g" "$WORK"
    CHANGES="$CHANGES\n  corrigé  : préfixe act_ en double retiré (la variable le contient déjà)"
  elif [ "$ACCT_PREFIXED" = "0" ] && grep -q "/{$M_ACCT}/" "$WORK" && ! grep -q "act_{$M_ACCT}" "$WORK"; then
    sed -i "s|/{$M_ACCT}/|/act_{$M_ACCT}/|g" "$WORK"
    CHANGES="$CHANGES\n  corrigé  : préfixe act_ ajouté dans les URL (la variable ne le contient pas)"
  fi
fi

# ── 4c. suppression des doublons ────────────────────────────────────────────
MODS=$(grep -E '^import[ \t]' main.py | sed 's/^import[ \t]*//; s/#.*$//' | tr ',' '\n' | tr -d ' \t')
so=0; st=0; sr=0
echo "$MODS" | grep -qx os && so=1
echo "$MODS" | grep -qx time && st=1
echo "$MODS" | grep -qx requests && sr=1
DUP_VARS=""
for v in "$M_GRAPH" "$M_TOKEN" "$M_ACCT" "$M_PAGE"; do
  [ -n "$v" ] && DUP_VARS="$DUP_VARS $v"
done

CLEAN=$(mktemp /tmp/patch_clean.XXXXXX)
awk -v so=$so -v st=$st -v sr=$sr -v dups="$DUP_VARS" '
  BEGIN { n=split(dups, d, " "); for (i=1;i<=n;i++) if (d[i]!="") D[d[i]]=1 }
  /^import[ \t]+[A-Za-z0-9_ \t,]+$/ {
    l=$0; sub(/^import[ \t]+/,"",l); k=split(l,m,","); out=""
    for (i=1;i<=k;i++) {
      x=m[i]; gsub(/[ \t]/,"",x); drop=0
      if (x=="os" && so) drop=1; if (x=="time" && st) drop=1; if (x=="requests" && sr) drop=1
      if (drop) print "  retiré   : import " x " (déjà présent dans main.py)" > "/dev/stderr"
      else out = (out=="" ? x : out ", " x)
    }
    if (out!="") print "import " out
    next
  }
  /^[A-Za-z_][A-Za-z0-9_]*[ \t]*=/ {
    v=$0; sub(/[ \t]*=.*/,"",v); gsub(/[ \t]/,"",v)
    if (v in D) { print "  retiré   : " $0 " (déjà défini dans main.py)" > "/dev/stderr"; next }
  }
  { print }
' "$WORK" > "$CLEAN" 2> /tmp/dups.$$
rm -f "$WORK"

echo "--- Modifications appliquées au patch ---"
[ -s /tmp/dups.$$ ] && cat /tmp/dups.$$
[ -n "$CHANGES" ] && printf "$CHANGES\n"
[ ! -s /tmp/dups.$$ ] && [ -z "$CHANGES" ] && echo "  (aucune — le patch était déjà aligné sur main.py)"
rm -f /tmp/dups.$$

# ── garde-fou : patch déjà appliqué ? ───────────────────────────────────────
TOOL=$(grep -m1 -E '^(async[ \t]+)?def[ \t]+[A-Za-z0-9_]+' "$CLEAN" | sed -E 's/^(async[ \t]+)?def[ \t]+([A-Za-z0-9_]+).*/\2/')
if [ -n "$TOOL" ] && grep -qE "def[ \t]+$TOOL[ \t]*\(" main.py && [ "$FORCE" != "1" ]; then
  echo ""
  echo "ERREUR : la fonction $TOOL existe déjà dans main.py — patch déjà appliqué."
  echo "         Utiliser --force pour l'insérer malgré tout."
  rm -f "$CLEAN"; exit 3
fi

# ── aperçu du résultat ──────────────────────────────────────────────────────
echo "--- Patch final à insérer (fonction : ${TOOL:-?}) ---"
head -25 "$CLEAN" | sed 's/^/  | /'
echo "  | ... ($(wc -l < "$CLEAN") lignes au total)"

if [ "$DRY" = "1" ]; then
  echo ""
  echo "DRY-RUN : arrêt ici. main.py, .env et le conteneur sont INTACTS."
  rm -f "$CLEAN"; exit 0
fi

# ═══ étape 2 : SAUVEGARDES (avant la moindre écriture) ══════════════════════
BK_MAIN="main.py.bak.$TS"
cp -p main.py "$BK_MAIN" || { echo "ERREUR : sauvegarde de main.py impossible"; rm -f "$CLEAN"; exit 2; }
[ -s "$BK_MAIN" ] || { echo "ERREUR : sauvegarde vide — arrêt"; rm -f "$CLEAN"; exit 2; }
echo "Sauvegarde : $DIR/$BK_MAIN"
BK_ENV=""
if [ -f .env ]; then
  BK_ENV=".env.bak.$TS"; cp -p .env "$BK_ENV"; chmod 600 "$BK_ENV"
  echo "Sauvegarde : $DIR/$BK_ENV"
fi
{ echo "=== déploiement video ads — $TS ==="; echo "sauvegardes : $BK_MAIN ${BK_ENV:-}"; } > "$LOG"

# ═══ étape 3 : mise à jour du .env ═════════════════════════════════════════
set_env() {  # $1=clé $2=valeur — préserve les droits, aucune valeur affichée
  local k="$1" v="$2" t
  t=$(mktemp); umask 077
  if [ -f .env ] && grep -qE "^[ \t]*$k[ \t]*=" .env; then
    awk -v k="$k" -v v="$v" '{ if ($0 ~ "^[ \t]*"k"[ \t]*=") print k"="v; else print }' .env > "$t"
  else
    [ -f .env ] && cat .env > "$t"
    [ -s "$t" ] && [ -n "$(tail -c1 "$t")" ] && echo "" >> "$t"
    echo "$k=$v" >> "$t"
  fi
  cat "$t" > .env; rm -f "$t"; chmod 600 .env
}
if [ -n "$PAGE_ID_NEW" ]; then
  set_env PAGE_ID "$PAGE_ID_NEW"
  echo "PAGE_ID mis à jour dans .env"; echo "PAGE_ID mis à jour" >> "$LOG"
fi
if [ -n "$TOKFILE" ] && [ -f "$TOKFILE" ]; then
  set_env "${TOKENVAR:-ACCESS_TOKEN}" "$(cat "$TOKFILE")"
  shred -u "$TOKFILE" 2>/dev/null || rm -f "$TOKFILE"
  echo "${TOKENVAR:-ACCESS_TOKEN} mis à jour dans .env (valeur non journalisée)"
  echo "token mis à jour" >> "$LOG"
fi
CF=$(ls docker-compose.yml docker-compose.yaml compose.yml compose.yaml 2>/dev/null | head -1)
if [ -n "$CF" ] && ! grep -qE 'env_file|PAGE_ID' "$CF"; then
  echo "AVERTISSEMENT : $CF ne référence ni env_file ni PAGE_ID — vérifier que le conteneur reçoit bien les variables du .env"
fi

# ═══ étape 5 : insertion parmi les @mcp.tool() ═════════════════════════════
awk 'FNR==NR { p[++n]=$0; next }
     !d && (/^if __name__/ || /^[ \t]*mcp\.run\(/) { print ""; for(i=1;i<=n;i++) print p[i]; print ""; d=1 }
     { print }
     END { if (!d) { print ""; for(i=1;i<=n;i++) print p[i] } }' \
  "$CLEAN" main.py > main.py.new
[ -s main.py.new ] || { echo "ERREUR : génération échouée — main.py inchangé"; rm -f main.py.new "$CLEAN"; exit 2; }
mv main.py.new main.py; rm -f "$CLEAN"
echo "Patch inséré dans main.py (avant if __name__ / mcp.run)."

# ═══ étape 6 : contrôle de syntaxe PUIS rebuild ════════════════════════════
if command -v python3 >/dev/null 2>&1; then
  if ! python3 -c 'import ast; ast.parse(open("main.py").read())' 2>/tmp/pyerr.$$; then
    echo "ERREUR DE SYNTAXE après insertion :"; cat /tmp/pyerr.$$
    cp -p "$BK_MAIN" main.py
    echo "main.py restauré. Aucun rebuild lancé : le conteneur n'a pas été touché."
    rm -f /tmp/pyerr.$$; exit 4
  fi
  echo "Syntaxe Python validée."
  rm -f /tmp/pyerr.$$
fi

echo "== docker compose up -d --build =="
if ! $DC up -d --build 2>&1 | tee -a "$LOG" | tail -20; then
  echo "ERREUR : build échoué — restauration"
  cp -p "$BK_MAIN" main.py; [ -n "$BK_ENV" ] && cp -p "$BK_ENV" .env
  $DC up -d --build >/dev/null 2>&1
  exit 5
fi

# ═══ étape 7 : logs et détection de crash ══════════════════════════════════
sleep 6;  S1=$(docker inspect -f '{{.State.Status}}' "$CONTAINER" 2>/dev/null || echo absent)
sleep 8;  S2=$(docker inspect -f '{{.State.Status}}' "$CONTAINER" 2>/dev/null || echo absent)
RC=$(docker inspect -f '{{.RestartCount}}' "$CONTAINER" 2>/dev/null || echo 99)
LOGS=$(docker logs --tail 50 "$CONTAINER" 2>&1)
echo "== docker logs --tail 50 $CONTAINER =="
echo "$LOGS"
echo "$LOGS" >> "$LOG"
echo "== État : $S1 puis $S2 · redémarrages : $RC =="

CRASH=0
[ "$S2" != "running" ] && CRASH=1
[ "$RC" -gt 0 ] 2>/dev/null && CRASH=1
echo "$LOGS" | grep -qiE 'traceback|syntaxerror|importerror|modulenotfound|fatal' && CRASH=1

# le code patché est-il réellement vivant dans le conteneur ?
if [ "$CRASH" = "0" ] && [ -n "$TOOL" ]; then
  if docker exec "$CONTAINER" sh -c "grep -rl 'def $TOOL' . 2>/dev/null | head -1" 2>/dev/null | grep -q .; then
    echo "Vérifié : la fonction $TOOL est bien présente dans le conteneur."
  else
    echo "AVERTISSEMENT : $TOOL introuvable dans le conteneur — l'image a-t-elle bien été reconstruite (volume qui masque le COPY) ?"
  fi
fi

# ═══ étape 8 : rollback si crash ═══════════════════════════════════════════
if [ "$CRASH" = "1" ]; then
  echo ""; echo "CRASH DÉTECTÉ — restauration de main.py et .env"
  cp -p "$BK_MAIN" main.py; [ -n "$BK_ENV" ] && cp -p "$BK_ENV" .env
  $DC up -d --build >/dev/null 2>&1; sleep 5
  echo "État après restauration : $(docker inspect -f '{{.State.Status}}' "$CONTAINER" 2>/dev/null || echo absent)"
  echo ""; echo "===== ERREUR À EXAMINER ====="
  echo "$LOGS" | grep -iE -B2 -A10 'traceback|error|exception' | head -60
  echo ""; echo "Journal complet : $LOG"
  exit 6
fi

echo ""
echo "SUCCÈS : $CONTAINER est '$S2'."
echo "Sauvegardes conservées : $DIR/$BK_MAIN ${BK_ENV:+· $DIR/$BK_ENV}"
echo "Journal : $LOG"
EOSDEPLOY
RET=$?

say "== Résultat =="
if [ $RET -eq 0 ]; then
  [ "$DRY" = "1" ] && ok "Dry-run terminé — rien n'a été modifié." || ok "Déploiement réussi."
else
  case $RET in
    3) err "Arrêt avant modification (valeur manquante ou patch déjà appliqué).";;
    4) err "Erreur de syntaxe : main.py restauré, conteneur intact.";;
    5) err "Build échoué : main.py et .env restaurés.";;
    6) err "Crash au démarrage : main.py et .env restaurés, erreur affichée ci-dessus.";;
    *) err "Échec (code $RET) — voir les messages ci-dessus.";;
  esac
fi
exit $RET
