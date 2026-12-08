# Scans d'appartements à Paris

Site statique des rapports de veille locative pour Adama : 3 pièces / 2 chambres, jusqu'à 2 500 € par mois, Paris intra-muros. Trois passages par semaine (lundi, mercredi, vendredi).

Adresse prévue : <https://adamsvibe.github.io/paris-appart-scan/>

Tout le texte du site est en français. Ajouter un scan, c'est ajouter **un seul fichier JSON**. Le workflow GitHub Actions reconstruit les pages.

## Voir le site en local

```bash
python3 scripts/build.py
python3 -m http.server -d _site 8000
```

Puis ouvrir <http://127.0.0.1:8000/>. Le dossier `_site/` est généré et n'est pas versionné. Python 3 suffit, sans dépendance à installer.

## Ajouter un scan

Déposer un fichier :

```text
data/scans/AAAA-MM-JJ.json
```

Le nom du fichier doit être exactement la date du champ `date`. Exemple pour le 10 décembre 2026 : `data/scans/2026-12-10.json`. Un jour = un fichier : un second passage le même jour s'ajoute dans ce JSON, les annonces déjà présentes restent. Le site refuse deux fichiers pour la même date.

```json
{
  "date": "2026-12-10",
  "criteres": "location, 3 pièces / 2 chambres, max 2 500 €/mois, Paris intra-muros.",
  "sites_lus": ["Foncia", "Century 21"],
  "sites_non_lus": ["SeLoger (anti-bot)"],
  "annonces": [
    {
      "titre": "3 pièces, rue Exemple",
      "loyer": 1800,
      "loyer_affiche": "1 800 € CC",
      "surface_m2": 55.2,
      "arrondissement": 11,
      "emplacement": "rue Exemple",
      "vendeur": "Foncia",
      "meuble": "non meublé",
      "lien": "https://exemple.fr/annonce",
      "date_publication": "2026-12-08",
      "date_disponibilite": "immédiate"
    }
  ]
}
```

Règles que le build vérifie (un JSON invalide fait échouer la génération et l'intégration continue) :

| Champ | Règle |
| --- | --- |
| `date` | `AAAA-MM-JJ`, identique au nom du fichier |
| `criteres` | texte du passage (les arrondissements couverts peuvent changer d'un scan à l'autre) |
| `sites_lus`, `sites_non_lus` | listes de textes ; la raison peut rester entre parenthèses |
| `titre` | texte |
| `loyer` | nombre en euros, pour le tri et le filtre. Ne pas y ajouter un parking facturé à part |
| `loyer_affiche` | facultatif. Libellé tel que relevé, par ex. `1 716 € CC` ou `2 361 € (+120 € parking obligatoire)`. Sinon le site formate `loyer` |
| `surface_m2` | nombre avec un point (`51.2`), ou `null` |
| `arrondissement` | entier de 1 à 20, pas `15e` |
| `emplacement`, `vendeur` | textes |
| `meuble` | exactement `non meublé`, `non précisé` ou `meublé` |
| `lien` | URL `https://` |
| `source` | facultatif. Portail d'origine, par ex. `SeLoger` |
| `note` | facultatif. Précision affichée sous le titre (colocation, bail, etc.) |
| `chambres` | facultatif. Entier, ou absent si le nombre est inconnu |
| `date_publication` | facultatif. Date de mise en ligne, `AAAA-MM-JJ`, ou `null`. Absente ou nulle : « — » |
| `date_disponibilite` | facultatif. Date de disponibilité, `AAAA-MM-JJ`, le texte `immédiate`, ou `null`. Absente ou nulle : « — » |
| `resume` | facultatif, sur le rapport. Phrase affichée en tête de page (sites bloqués, doublons) |

Aucun autre champ n'est accepté : une faute de frappe fait échouer le build au lieu d'être ignorée. Le schéma descriptif est dans [`data/scan.schema.json`](data/scan.schema.json). Le rapport du 8 décembre 2026 sert d'exemple complet : [`data/scans/2026-12-08.json`](data/scans/2026-12-08.json).

Chaque rapport reste une page (`/scans/2026-12-08/`). L'accueil les liste du plus récent au plus ancien. La page « Toutes les annonces » réunit toutes les lignes, sans dédoublonner : une fiche revue au scan suivant apparaît deux fois, avec la date de chaque passage.

## Zones

Le site range chaque annonce dans une zone à partir de `arrondissement`. Ce classement n'est pas écrit dans le JSON du scan. Il se règle dans [`data/zones.json`](data/zones.json) : l'ordre du fichier est l'ordre d'affichage. Une zone dont `arrondissements` vaut `null` reçoit tous les arrondissements non cités dans les zones précédentes.

Réglage actuel :

| Zone | Arrondissements |
| --- | --- |
| Paris Centre | 1er, 2e, 3e, 4e |
| Autour du centre | 9e, 10e, 11e, 13e |
| Reste de Paris | tous les autres |

Sur chaque rapport, les annonces restent groupées par ameublement à l'intérieur de la zone, non meublé d'abord.

Commit du fichier JSON sur `main` (ou via une pull request). Aucune page HTML à éditer.

## Déploiement

[`.github/workflows/pages.yml`](.github/workflows/pages.yml) enchaîne `actions/configure-pages`, `actions/upload-pages-artifact` et `actions/deploy-pages`.

- Sur une pull request : le site est seulement généré, pour vérifier le JSON.
- À chaque push sur `main` : le site est généré puis publié. On peut aussi relancer le workflow à la main (onglet Actions → Pages → Run workflow).

Les liens du site sont relatifs, donc la même génération sert en local et sous `/paris-appart-scan/`.

### Étape manuelle, une seule fois

Le dépôt est privé et GitHub Pages n'est pas activé. Le jeton du workflow ne peut pas le faire à votre place. À faire dans les réglages du dépôt, dans cet ordre :

1. Rendre le dépôt public : **Settings → General → Danger Zone → Change repository visibility → Make public**. Pages sur un dépôt privé demande un forfait payant ; un dépôt public suffit.
2. Choisir GitHub Actions comme source : **Settings → Pages → Build and deployment → Source → GitHub Actions**. Ne pas choisir « Deploy from a branch » : les pages sont produites par le workflow, pas commitées.
3. Fusionner la pull request qui ajoute le site, pour que le workflow soit sur `main`. S'il a déjà échoué parce que l'étape 2 n'était pas faite, ouvrir **Actions → Pages → Run workflow**.
4. Quand le déploiement est vert, le site répond à <https://adamsvibe.github.io/paris-appart-scan/>.

Le premier déploiement crée l'environnement `github-pages`. S'il est protégé, autoriser les déploiements depuis `main`.
