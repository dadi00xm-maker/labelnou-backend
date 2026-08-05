# Déploiement du patch « video ads » sur le VPS meta-mcp

## Où lancer ce script

Depuis **une machine ayant l'accès SSH au VPS** : PC Windows via Git Bash,
macOS/Linux, ou une session Claude Code **locale**.

Une session Claude Code **web** (claude.ai/code) ne peut pas le faire :
son conteneur cloud n'a d'accès sortant qu'en HTTPS via un proxy — le port 22
vers `82.29.168.37` y est bloqué (vérifié), et aucune clé SSH n'y est présente.

## Une seule commande

```bash
./deploy_video_ads.sh /chemin/vers/patch_video_ads.py
```

Le script demande lui-même ce qui lui manque. Rien d'autre à préparer.

### Options

| Option | Effet |
| --- | --- |
| `--dry-run` | Analyse complète + aperçu du patch adapté, **sans rien écrire** |
| `--rotate-token` | Demande un nouveau token système (saisie masquée) et l'écrit dans `.env` |
| `--page-id ID` | Fournit le PAGE_ID sans passer par la saisie interactive |
| `--vps-path CHEMIN` | Le patch est déjà sur le VPS |
| `--force` | Passe outre un token incomplet ou un patch déjà appliqué |
| `--no-verify` | Saute les appels de vérification à l'API Graph |

Premier réflexe conseillé : `--dry-run` pour voir exactement ce qui sera fait.

## Sécurité des secrets

Aucun secret ne transite par le chat, ni par l'historique shell, ni par `argv` :

- saisie du token **masquée** (`read -rs`) ;
- transmission au VPS **par stdin**, jamais en ligne de commande — donc
  invisible dans `ps` ;
- écriture dans `.env` en `umask 077`, fichier remis en `chmod 600` ;
- fichier temporaire effacé au `shred` immédiatement après, y compris si le
  script est interrompu (`trap EXIT`) ;
- la valeur du token n'est jamais affichée ni journalisée (seule sa longueur
  est indiquée, à titre de contrôle).

## Ce que fait le script

**0. Vérification réelle des permissions** — avant toute modification, le
script interroge l'API Graph (`debug_token`, repli sur `/me/permissions`) et
compare les permissions du token à celles requises : `ads_management`,
`pages_manage_posts`, `pages_read_engagement`. Si `pages_manage_posts` manque,
il s'arrête **avant d'avoir touché quoi que ce soit** en indiquant que l'upload
vidéo échouerait avec une erreur Graph 200. Il signale aussi un token à durée
limitée. Le PAGE_ID est validé en affichant le **nom de la Page** — confirmation
visuelle qu'il s'agit bien de la bonne page.

**1. Localisation** du projet meta-mcp : `docker inspect` (label compose), avec
repli sur la recherche d'un fichier compose référençant le conteneur.

**2. Sauvegardes** de `main.py` **et** `.env`, suffixées `.bak.AAAAMMJJ-HHMMSS`,
vérifiées non vides. Aucune écriture n'a lieu avant leur création.

**3. Mise à jour du `.env`** : `PAGE_ID`, et le token si `--rotate-token`. Une
clé existante est remplacée sur place, sinon ajoutée. Avertissement si le
fichier compose ne référence ni `env_file` ni `PAGE_ID`.

**4. Analyse et adaptation du patch** — c'est le cœur du script :

- détection du nommage **réellement utilisé** dans `main.py` : variable d'URL
  Graph (`GRAPH`, `GRAPH_URL`, `GRAPH_API`…), token (`TOKEN`, `ACCESS_TOKEN`,
  `META_TOKEN`…), compte publicitaire, page ;
- **renommage des identifiants du patch** pour coller à l'existant, au lieu de
  créer une variable concurrente ;
- gestion du préfixe `act_` : détecté depuis `.env` **et** depuis `main.py`,
  puis retiré s'il ferait doublon, ou ajouté s'il manque dans les URL ;
- **suppression des lignes en doublon** (`import os/time/requests`, y compris
  les formes combinées `import os, json`, et les affectations de variables déjà
  définies), **chaque suppression étant affichée** ;
- refus d'insérer si la fonction existe déjà dans `main.py` (`--force` pour
  outrepasser) — et ce refus intervient **avant** la création des sauvegardes,
  donc sans effet de bord.

**5. Insertion** avant `if __name__` / `mcp.run(`, donc parmi les autres
`@mcp.tool()`. Le reste du fichier n'est pas touché.

**6. Contrôle de syntaxe Python** (`ast.parse`) **avant** le rebuild : en cas
d'erreur, `main.py` est restauré et le conteneur n'est jamais redémarré. Puis
`docker compose up -d --build`.

**7. Vérification** : `docker logs --tail 50`, état du conteneur mesuré deux
fois à 8 s d'intervalle, compteur de redémarrages, recherche de `traceback` /
`SyntaxError` / `ImportError` dans les logs, et contrôle que la fonction patchée
est bien **présente dans le conteneur** (détecte le cas classique du volume qui
masque le `COPY` du Dockerfile).

**8. Rollback automatique** en cas d'échec : restauration de `main.py` **et**
`.env`, rebuild, puis affichage de l'extrait d'erreur. Un journal horodaté est
conservé dans le dossier du projet.

## Codes de sortie

| Code | Signification |
| --- | --- |
| 0 | Succès (ou dry-run terminé) |
| 2 | Projet/patch introuvable, ou sauvegarde impossible |
| 3 | Valeur manquante, ou patch déjà appliqué — **rien n'a été modifié** |
| 4 | Erreur de syntaxe : `main.py` restauré, conteneur **jamais redémarré** |
| 5 | Build échoué : `main.py` et `.env` restaurés |
| 6 | Crash au démarrage : `main.py` et `.env` restaurés, erreur affichée |

## Tests

La logique d'analyse, d'insertion et de rollback a été validée hors ligne sur
des maquettes, Docker étant simulé :

- **nommage différent** (`GRAPH_URL` / `ACCESS_TOKEN`, compte déjà préfixé
  `act_`) → renommages corrects, préfixe `act_` dédoublé retiré, 6 doublons
  supprimés, `PAGE_ID` conservé car absent de `main.py`, fichier résultant
  validé par `ast.parse` ;
- **crash simulé** → détection, restauration de `main.py` et `.env` à
  l'identique, code 6 ;
- **double exécution** → refus au 2ᵉ passage, une seule définition de la
  fonction, aucune sauvegarde parasite.
