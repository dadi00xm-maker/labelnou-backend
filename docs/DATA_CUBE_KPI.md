# Data, Cube, KPI — expliqué simplement

> Tu as entendu « il te faut un data cube avec des KPI » et tu n'as pas compris ?
> Ce document explique les 3 mots, puis montre exactement comment c'est fait
> dans ce backend.

## 1. Les 3 mots en une phrase

| Mot | Ce que c'est | Chez Labelnou |
|---|---|---|
| **Data** | tes données brutes, telles qu'elles sortent de la source | les commandes Shopify (JSON) |
| **Cube** | ces données rangées pour être **découpées** dans tous les sens | table `fact_sales` dans SQLite |
| **KPI** | un chiffre **suivi dans le temps** qui dit si ça va bien ou mal | « CA du mois : 51 252 TND, +4,1 % » |

L'ordre compte : **on ne peut pas faire de KPI sans cube, ni de cube sans data propre.**

---

## 2. Étape 1 — la Data : choisir le « grain »

Le **grain**, c'est « une ligne de ma table = quoi exactement ? ».
C'est LA décision la plus importante. Ici :

> **1 ligne = 1 article dans 1 commande.**

Une commande de 3 produits différents devient donc **3 lignes**.

Pourquoi si fin ? Parce qu'on peut toujours **remonter** (additionner les lignes
pour avoir le CA du mois), mais jamais **redescendre** (si tu ne stockes que le CA
du mois, tu ne sauras jamais quel produit l'a fait).

```
Commande Shopify #1042                     ->   3 lignes dans fact_sales
{                                               ┌──────────────────────────────┐
  "id": 1042,                                   │ #1042 | Hoodie   | 1 | 139.0 │
  "created_at": "2026-08-15T14:30:00+01:00",    │ #1042 | T-shirt  | 2 |  98.0 │
  "line_items": [ ... 3 articles ... ]          │ #1042 | Casquette| 1 |  39.0 │
}                                               └──────────────────────────────┘
```

C'est le rôle de `app/etl.py` (**ETL** = Extract, Transform, Load) :
- **Extract** : `app/shopify.py` va chercher les commandes chez Shopify ;
- **Transform** : `app/etl.py` aplatit chaque commande en lignes ;
- **Load** : `app/warehouse.py` écrit les lignes dans SQLite.

---

## 3. Étape 2 — le Cube : dimensions × mesures

Une ligne de faits contient deux types de colonnes, et il faut savoir les distinguer :

- **Dimensions** = du texte, ça sert à **découper** → *par quoi ?*
  `day`, `week`, `month`, `product`, `city`, `channel`, `vendor`, `customer`…
- **Mesures** = des nombres, ça s'**additionne** → *combien ?*
  `quantity`, `gross_sales`, `discounts`, `refunds`, `net_sales`…

Le mot « cube » vient de là : imagine 3 axes.

```
                      net_sales (la mesure dans chaque case)
        city ▲
             │   ┌────┬────┬────┐
      Sousse │   │    │    │    │
             │   ├────┼────┼────┤
       Sfax  │   │    │ 👈 │    │     ← case = ventes à Tunis,
             │   ├────┼────┼────┤        en juillet, via Instagram
       Tunis │   │    │    │    │
             └───┴────┴────┴────┴──▶ month
                /  juin juil août
      channel  ↙   (web / instagram / whatsapp)
```

« Faire un cube », ce n'est pas construire 3 axes en dur : c'est écrire **une**
fonction qui accepte *n'importe quelle* combinaison d'axes. En SQL, ça se résume à :

```sql
SELECT   month, channel,              -- les dimensions demandées  (GROUP BY)
         SUM(net_sales), COUNT(DISTINCT order_id)   -- les mesures demandées
FROM     fact_sales
WHERE    day BETWEEN '2026-07-01' AND '2026-07-31'  -- les filtres
GROUP BY month, channel
ORDER BY SUM(net_sales) DESC;
```

C'est exactement ce que fait `app/cube.py`. Les noms de dimensions et de mesures
sont sur **liste blanche** (dictionnaires `DIMENSIONS`, `MEASURES`, `FILTERS`) :
rien de ce que tape l'utilisateur n'entre dans le SQL, seules des clés connues
sont traduites en colonnes. C'est ce qui empêche l'injection SQL.

---

## 4. Étape 3 — les KPI

Un KPI (*Key Performance Indicator*) = **une mesure + une période + une comparaison + un sens**.

`51 252` tout seul ne veut rien dire. Un KPI, c'est :

```json
{
  "label": "Chiffre d'affaires net",
  "value": 51252.65,          // du 21/07 au 19/08
  "previous": 49235.70,       // les 30 jours d'avant, même longueur
  "delta_pct": 4.1,           // +4,1 %
  "better": "up",             // ici, monter = bon signe
  "is_better": true
}
```

Le « sens » (`better`) compte : pour le **taux de remboursement**, monter est une
mauvaise nouvelle. C'est pour ça que le catalogue de KPI (`app/kpi.py`) porte
`better: "up"` ou `better: "down"`.

Les KPI livrés ici :

| KPI | Calcul | Monter = |
|---|---|---|
| Chiffre d'affaires net | `SUM(prix×qté − remises − remboursements)` | 🟢 bien |
| Commandes | `COUNT(DISTINCT order_id)` | 🟢 bien |
| Panier moyen (AOV) | CA net ÷ commandes | 🟢 bien |
| Articles vendus | `SUM(qté − qté remboursée)` | 🟢 bien |
| Clients uniques | `COUNT(DISTINCT customer_id)` | 🟢 bien |
| Articles par commande | articles ÷ commandes | 🟢 bien |
| Taux de remise | remises ÷ CA brut | 🔴 mal |
| Taux de remboursement | remboursements ÷ CA brut | 🔴 mal |

**Règle d'or : une définition, écrite une fois, à un seul endroit.** Si le CA se
calcule dans 3 fichiers différents, tu auras 3 chiffres différents en réunion.
Ici tout part de `fact_sales` et des dictionnaires de `app/cube.py`.

---

## 5. Comment c'est branché dans ce repo

```
Shopify ──▶ app/shopify.py ──▶ app/etl.py ──▶ app/warehouse.py ──▶ data/cube.db
  (API)        Extract          Transform        Load               (SQLite)
                                                                        │
                                            app/cube.py  ◀──────────────┘
                                         (dimensions × mesures)
                                                  │
                                            app/kpi.py
                                    (période + comparaison + sens)
                                                  │
                                            app/api.py  ──▶  routes HTTP
```

| Fichier | Rôle |
|---|---|
| `app/config.py` | variables d'environnement |
| `app/shopify.py` | appel de l'API Shopify (commandes, pagination) |
| `app/etl.py` | commande Shopify → lignes de faits |
| `app/warehouse.py` | schéma SQLite + écriture + état du cube |
| `app/cube.py` | requête générique dimensions × mesures |
| `app/kpi.py` | KPI, séries temporelles, classements |
| `app/demo.py` | commandes fictives pour tester sans Shopify |
| `app/api.py` | routes FastAPI |

---

## 6. Essayer en 3 commandes

```bash
pip install -r requirements-dev.txt

# 1. remplir le cube avec des données fictives (aucun token Shopify nécessaire)
python3 seed_demo.py 120

# 2. lancer le serveur
python3 main.py

# 3. ouvrir la doc interactive
#    http://localhost:3457/docs
```

Avec de vraies données Shopify, remplace l'étape 1 par :

```bash
curl -X POST "http://localhost:3457/cube/refresh?days=90"
```

---

## 7. Les routes

| Route | À quoi ça sert |
|---|---|
| `GET /cube/catalog` | la liste des dimensions, mesures et filtres disponibles |
| `GET /cube/status` | combien de lignes, quelle période, dernier chargement |
| `POST /cube/refresh?days=90` | recharge les commandes Shopify dans le cube |
| `POST /cube/seed-demo?days=120` | remplit avec des données fictives (`CUBE_DEMO_ENABLED=true`) |
| `GET /cube/query` | **le cube** : n'importe quel découpage |
| `GET /kpi` | **le tableau de bord** : tous les KPI + comparaison |
| `GET /kpi/timeseries` | une courbe (CA par jour / semaine / mois) |
| `GET /kpi/top` | un classement (top produits, villes, canaux) |

Exemples :

```bash
# CA et commandes par mois et par canal
curl "localhost:3457/cube/query?dimensions=month,channel&measures=net_sales,orders,aov&date_from=2026-01-01&date_to=2026-12-31"

# Tous les KPI du mois d'août, comparés à juillet
curl "localhost:3457/kpi?date_from=2026-08-01&date_to=2026-08-31"

# Les mêmes KPI, mais uniquement pour les ventes WhatsApp
curl "localhost:3457/kpi?channel=whatsapp"

# CA jour par jour (prêt à tracer en graphique, sans trous)
curl "localhost:3457/kpi/timeseries?measure=net_sales&granularity=day"

# Top 10 produits
curl "localhost:3457/kpi/top?dimension=product&measure=net_sales&limit=10"
```

Tous les filtres (`channel`, `city`, `country`, `vendor`, `sku`, `product_id`,
`customer`, `financial_status`, `fulfillment_status`) marchent sur **toutes** les
routes de lecture.

---

## 8. Ajouter quelque chose

**Une dimension** (ex. « type d'appareil ») :
1. ajoute la colonne dans `SCHEMA` et `FACT_COLUMNS` (`app/warehouse.py`) ;
2. remplis-la dans `transform_order()` (`app/etl.py`) ;
3. déclare-la dans `DIMENSIONS` (`app/cube.py`) ;
4. recharge le cube (`POST /cube/refresh`) — les anciennes lignes n'ont pas la
   nouvelle colonne tant qu'elles ne sont pas rechargées.

**Une mesure** : une entrée dans `MEASURES` (`app/cube.py`), c'est tout.

**Un KPI** : une entrée dans `KPI_CATALOG` (`app/kpi.py`) ; s'il s'agit d'un
ratio, ajoute son calcul dans `_derive()`.

---

## 9. Conventions de calcul (à connaître avant de citer un chiffre)

- **CA net** = prix × quantité − remises − remboursements. **La livraison n'est
  pas comptée** (c'est du CA produit).
- Les commandes **annulées** sont exclues par défaut (`include_cancelled=true`
  pour les inclure).
- Les dates sont **normalisées en UTC**. Une commande passée à 00h30 à Tunis
  (UTC+1) compte sur le jour précédent. Si tu veux l'heure locale, il faudra
  décaler dans `time_dimensions()` (`app/etl.py`).
- Recharger une période **ne crée pas de doublons** : la clé
  `(order_id, line_id)` remplace la ligne existante. C'est comme ça qu'on
  récupère les remboursements arrivés après la vente — donc recharge une fenêtre
  large (60-90 jours), pas seulement hier.
- `COUNT(DISTINCT customer_id)` ignore les commandes sans client identifié.

---

## 10. Limites actuelles et suites possibles

- SQLite convient jusqu'à quelques millions de lignes ; au-delà, passer à
  PostgreSQL (le SQL est quasi identique).
- Le cube ne se rafraîchit pas tout seul : il faut appeler `/cube/refresh`
  (cron, worker Railway, ou webhook Shopify `orders/create` + `refunds/create`).
- Pas encore de dimension « nouveau client vs client existant », ni de coût
  d'acquisition (il faudrait croiser avec les données Meta Ads).
- Pas d'authentification sur les routes : à ajouter avant de les exposer
  publiquement.
