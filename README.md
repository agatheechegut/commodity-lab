# Commodity Lab

Plateforme d'analyse des matières premières : une carte interactive, des données sourcées et une chaîne de six agents qui transforme l'actualité en **résumé vérifié, puis analyse**. Première tranche : le cuivre, de bout en bout. Les autres matières suivront le même gabarit.

## Principe

| Couche | Qui | Règle |
|---|---|---|
| Données | code (USGS, puis Comtrade, EIA, FAO) | Chaque chiffre garde sa source, son URL et sa date. Jamais de LLM. |
| Actualité | 6 agents | Chaque fait porte une citation exacte, retrouvée par code dans la page. |
| Publication | contrôleur + toi | Aucun chiffre sans source. Relecture humaine avant diffusion. |

### Les agents (`pipeline/agents/`)

1. **Collecteur** (code) : flux RSS, filtre, dédoublonnage, texte intégral.
2. **Extracteur** (LLM) : faits atomiques + citation mot pour mot.
3. **Vérificateur** (code + LLM avec un prompt séparé) : citation retrouvée dans la page (`rapidfuzz` ≥ 95), chiffres de l'affirmation présents dans la citation, recherche d'une **2e origine indépendante**. Les reprises d'une même dépêche (Reuters sur CTV, Kitco, Devdiscourse…) comptent pour une seule origine (`syndication_groups` dans la config).
4. **Résumeur** (LLM) : 3 à 5 puces neutres, chacune référencée `[F1]`.
5. **Analyste** (LLM) : grille en 5 questions (quoi, ampleur, durée, substitution, prix et risque). Il ne calcule jamais lui-même : il déclare des formules, exécutées par `safe_eval`, qui refuse tout opérande non sourcé.
6. **Contrôleur** (code + LLM) : chaque chiffre du texte doit exister dans un fait ou une donnée, chaque référence doit exister, puis une relecture critique. Une révision est demandée ; si elle échoue encore, l'analyse est retirée et le résumé reste.

Statuts : `confirme` (≥ 2 origines), `source_unique`, `rejete` (listé dans `site/data/copper-run.json`).

## Démarrer

```bash
pip install -r requirements.txt
pytest -q                                   # garde-fous : citations, chiffres, calculs
python -m pipeline.run --offline            # chaîne complète sur données fictives, sans clé
python -m pipeline.run --data-only          # couche données seule → site/data/copper.json
GROQ_API_KEY=... python -m pipeline.run --days 4 --max-articles 5   # run réel, gratuit
cd site && python -m http.server 8000       # site sur http://localhost:8000
```

Le test hors-ligne prouve la chaîne : un fait dont la citation est inventée (« fonderie Omega ») est rejeté, deux faits sont confirmés par deux origines, un chiffre reste en source unique, le calcul de part de marché est fait par code.

## Mise en ligne sur GitHub

1. Crée un dépôt et pousse ce dossier.
2. *Settings → Secrets and variables → Actions* : ajoute le secret `GROQ_API_KEY` (gratuit, console.groq.com). Optionnel : `GEMINI_API_KEY` comme secours.
3. *Settings → Pages* : source **GitHub Actions**.
4. *Actions → Pipeline quotidien → Run workflow* pour le premier passage. Ensuite il tourne chaque matin (05:17 UTC), commit `site/data/` et redéploie le site.

## Modèles : gratuit par défaut

| Fournisseur | Prix | Clé | Rôle |
|---|---|---|---|
| Groq | gratuit, quota (~1 000 requêtes/jour, 8 000 tokens/min par modèle) | `GROQ_API_KEY` | par défaut : `openai/gpt-oss-120b` pour extraire, résumer, analyser, contrôler ; `qwen/qwen3.8-27b` (autre famille) pour vérifier |
| Gemini | gratuit, quota | `GEMINI_API_KEY` | secours quand Groq atteint son quota |
| Claude | payant à l'usage | `ANTHROPIC_API_KEY` | optionnel, meilleure qualité d'analyse |

GitHub Models a été fermé par GitHub le 30 juillet 2026 et n'est plus utilisé.

Ordre réglé par `LLM_PROVIDERS` (défaut `groq,gemini`). Un fournisseur qui renvoie « quota atteint » est sauté pour le reste du run ; si tous sont épuisés, les éléments restants sont abandonnés, jamais publiés sans contrôle. `--max-articles` (défaut 12) et `--max-calls` plafonnent un run. Le nombre d'appels par fournisseur est écrit dans `site/data/copper-run.json`.

Les quotas gratuits changent : vérifie-les sur la page de chaque fournisseur. Un modèle plus modeste fait surtout monter le nombre de faits rejetés, car les contrôles sont faits par code.

## Structure

```
pipeline/           agents, contrôles (checks.py), couche données, orchestrateur (run.py)
pipeline/config/    une fiche YAML par matière (mots-clés, flux, groupes de syndication)
data/sources/       données officielles versionnées (USGS MCS 2026, cuivre)
data/sites/         sites miniers (coordonnées approximatives, à remplacer par USGS MRDS)
site/               carte (d3 + topojson), panneau, vue méthode ; lit site/data/*.json
scripts/seed_events.py  événements du 6 déc. 2026 rédigés à la main, passés par les mêmes contrôles
tests/              tests des garde-fous et fixtures fictives
```

## Limites connues, à traiter ensuite

- Les flux Comtrade (cartes de flux entre pays) ne sont pas encore branchés : le connecteur est la prochaine étape.
- Les coordonnées des sites sont approximatives.
- Google News renvoie des liens de redirection : il faudra résoudre l'URL finale avant l'extraction du texte.
- Certains sites bloquent les robots ; ces articles sont ignorés (jamais publiés sans texte vérifiable).
- Le contrôleur ne remplace pas ta relecture : chaque événement est marqué « à relire ».

## Ajouter une matière

Copier `pipeline/config/commodities/copper.yaml`, ajouter le CSV de données officielles correspondant (USGS pour les métaux, EIA/JODI pour l'énergie, FAO/AMIS pour l'agri), puis ajouter la matière au workflow.
