# Réutiliser une preuve dans plusieurs programmes

Les certificats précédents couvraient deux binaires à la fois. Ici, le destinataire peut autoriser des remplacements de composants dans un **plan d’assemblage qu’il possède**, puis publier un module WebAssembly autonome. Une preuve d’équivalence entre deux versions d’un composant sert à tous ses appels dans le plan.

**Hypothèse.** Vérifier les composants une seule fois à l’échelle d’une livraison devrait réduire le coût de réception quand plusieurs fonctions utilisent les mêmes calculs. La garantie devrait rester valable lorsque les fonctions assemblées ont davantage d’entrées que les composants vérifiés.

## Essai mesuré le 5 décembre 2026

J’ai assemblé six réductions de mesures synthétiques. Trois calculs peuvent être remplacés grâce aux certificats de l’essai sur 32 bits. Il s’agit de l’écart absolu découvert par Relai, du seuil d’alerte spécialisé à 65 537 et de la moyenne entière qui évite l’élargissement à 64 bits. Le maximum est identique dans les deux versions. Les réductions de groupe font des moyennes successives par paires, avec un arrondi à chaque niveau.

| Livraison | Lectures et vérifications des certificats | Octets de preuves lus | Taille Wasm totale | Temps médian |
|---|---:|---:|---:|---:|
| Six modules produits séparément, sans cache partagé | 11 | 2 463 420 | 1 439 | 299,8 ms |
| Un module qui exporte les six fonctions | **3** | **756 014** | **993** | **93,7 ms** |

Les temps sont les médianes de cinq passages dans un environnement avec Python 3.13.5 et Wasmtime 37.0.0, sans solveur installé. Ils couvrent la lecture des binaires et certificats, la validation, l’assemblage et l’écriture. La recherche initiale des composants et de leurs certificats est commune et exclue. Les trois certificats occupent ensemble 229 619 octets après compression gzip séparée. Le gain mesuré compare deux modalités de livraison du même travail, chacune utilisant les mêmes certificats de composant.

Les trois preuves couvrent 78 sites d’appel dans six fonctions. Deux fonctions prennent chacune 32 entiers de 32 bits, soit **2¹⁰²⁴ tuples possibles par fonction**. Les sorties de l’artefact WebAssembly ont aussi concordé avec une implémentation Python indépendante sur 786 jeux d’entrées, dont des valeurs extrêmes. Ces tests vérifient le code d’assemblage sur des cas exécutés. La garantie sur toutes les entrées découle de l’équivalence de chaque composant et du fait que les deux versions utilisent le même plan.

## Reproduire et utiliser

Depuis le dossier de l’expérience, créer les artefacts avec Python 3.11 ou 3.13, Node.js 22 ou plus récent et les dépendances des deux expériences précédentes.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-proof.txt -r requirements-certificate.txt
sortie=$(mktemp -d)
.venv/bin/python examples/compose_demo.py "$sortie"
```

Le destinataire conserve `plan.json` et le répertoire `reference/`. La proposition contient les binaires `nom.wasm` et un certificat `nom.jsonl` pour chaque paire de binaires distincts. Des alias strictement identiques partagent la preuve du premier nom dans l’ordre alphabétique. Le récepteur n’a besoin que de Wasmtime, en plus de Python.

```bash
python3 -m venv "$sortie/recepteur"
"$sortie/recepteur/bin/python" -m pip install wasmtime==37.0.0
"$sortie/recepteur/bin/python" src/compose.py "$sortie/plan.json" "$sortie/reference" \
  "$sortie/proposal" --out "$sortie/telemetrie.wasm"
```

Le module est écrit en une fois après vérification. La commande renvoie un rapport JSON qui lie le plan, les binaires, les certificats acceptés et l’artefact par leurs empreintes. En cas de rejet, le module déjà en place reste disponible. Le test de substitution a tenté d’utiliser le certificat de la moyenne pour une variante qui se trompe sur une seule paire d’entrées. La livraison a été rejetée. Le banc d’essai peut être rejoué avec `examples/compose_demo.py "$sortie" --prepared` dans l’environnement du récepteur.

## Contrat et décision

Le plan JSON comporte une version `1` et un objet `pipelines`. Chaque fonction exportée déclare `inputs` (1 à 32), `steps` (jusqu’à 256 appels) et `result`, l’indice à renvoyer. Les entrées commencent à l’indice 0. Une étape `["nom", gauche, droite]` appelle le composant sur deux valeurs déjà disponibles et ajoute son résultat à la suite. Les composants exposent la fonction pure et totale `apply(i32, i32) -> i32` du vérificateur de certificats. L’assembleur copie leurs corps validés et génère des fonctions qui exécutent les étapes dans l’ordre.

Pour une même entrée, les premiers registres ont les mêmes valeurs dans les deux versions. Si les registres utilisés par une étape coïncident, son résultat coïncide aussi puisque les deux composants sont équivalents pour chaque paire. Ce raisonnement s’applique jusqu’au registre exporté. Il suppose que l’assembleur émet le bon câblage et que la traduction en clauses des composants est correcte. L’assembleur local et le vérificateur font donc partie des logiciels auxquels le destinataire fait confiance.

Ce mécanisme couvre le remplacement d’un composant au sein d’un plan approuvé. Une autre organisation des calculs, comme une réassociation des moyennes arrondies, demande sa propre justification. La déduplication se fait à l’intérieur d’une livraison et les certificats sont revérifiés lorsqu’une nouvelle commande démarre. La suite de l’expérience peut étudier la réutilisation entre versions, avec un registre local indexé par contenu et une invalidation lorsque le vérificateur change.
