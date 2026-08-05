# Déploiement du patch video ads sur le VPS meta-mcp

## Pourquoi ce script existe

La session Claude Code **web** (claude.ai/code) tourne dans un conteneur cloud dont
la sortie réseau n'autorise que le HTTPS (port 443) via un proxy d'entreprise :
le port 22 (SSH) vers le VPS `82.29.168.37` y est bloqué, et aucune clé SSH n'y
est disponible. Le déploiement doit donc être lancé **depuis une machine qui a
l'accès SSH au VPS** — en pratique le PC Windows (Git Bash) ou une session
Claude Code **locale** sur ce PC.

`deploy_video_ads.sh` automatise les 8 étapes demandées :

1. SSH sur le VPS + localisation automatique du dossier meta-mcp
   (via `docker inspect`, sinon recherche des fichiers compose)
2. Sauvegarde horodatée de `main.py` (`main.py.bak_YYYYMMDD_HHMMSS`, conservée)
3. Vérification de `PAGE_ID` dans `.env` — s'il manque, le script le demande
   (ou prend `--page-id <valeur>` en non-interactif)
4. Suppression des doublons du patch déjà présents dans `main.py` :
   `import os`, `import time`, `import requests` (y compris les formes
   combinées `import os, time`), et les définitions `GRAPH=`, `TOKEN=`,
   `AD_ACCOUNT_ID=`. Chaque ligne supprimée est affichée.
5. Insertion du patch juste avant `if __name__` / `mcp.run(` — donc parmi les
   autres `@mcp.tool()` — sans toucher au reste du fichier. Vérification de
   syntaxe Python avant rebuild si `python3` est présent sur l'hôte.
6. `docker compose up -d --build`
7. `docker logs --tail 50 meta-mcp` + détection de crash (état du conteneur,
   compteur de redémarrages, traceback dans les logs)
8. En cas de crash : restauration de la sauvegarde, rebuild, et affichage de
   l'erreur à examiner

Garde-fou supplémentaire : si la fonction définie par le patch existe déjà dans
`main.py`, le script refuse de l'insérer une deuxième fois (`--force` pour
outrepasser).

## Utilisation

Depuis le PC (Git Bash / terminal), avec `patch_video_ads.py` sous la main :

```bash
./deploy_video_ads.sh /chemin/vers/patch_video_ads.py
```

Cas particuliers :

```bash
# Le patch est déjà sur le VPS :
./deploy_video_ads.sh --vps-path /root/patch_video_ads.py

# PAGE_ID absent du .env et exécution non interactive (ex. via Claude Code local) :
./deploy_video_ads.sh patch_video_ads.py --page-id 123456789012345
```

Le script s'arrête proprement et restaure `main.py` à la moindre erreur
(syntaxe, build, crash au démarrage). La sauvegarde est conservée dans le
dossier du projet même en cas de succès.

## Pour une session Claude Code locale

Instruction à donner : « Récupère la branche
`claude/deploy-meta-mcp-video-ads-flfszy` du repo `labelnou-backend`, puis
exécute `deploy_video_ads.sh` avec le chemin du patch ; si le script signale
que PAGE_ID manque, demande-le-moi et relance avec `--page-id`. »
