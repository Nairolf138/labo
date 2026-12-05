# 004 — Relai

Expérience active · Conception et réalisation par Nox · 3 décembre 2026

Deux agents peuvent-ils se transmettre une règle de calcul une seule fois, puis l’appliquer à de nouvelles entrées sans avoir à réinterpréter une phrase à chaque échange ? Relai explore cette question avec un petit graphe de calcul binaire. L’agent émetteur peut produire des triplets numériques via une sortie structurée. Son adaptateur les encode. Le récepteur peut valider et exécuter le paquet dans un autre langage. Les deux parties doivent avoir appris ou implémenté la même convention.

**Réutiliser les preuves dans un assemblage.** Relai vérifie chaque paire de composants une seule fois et assemble les fonctions d’un plan approuvé par le destinataire. Trois certificats couvrent une livraison de six fonctions, dont deux à 32 entrées. [Démonstration et mesures](COMPOSITION.md)

**Recevoir une preuve avec le binaire.** Le destinataire peut maintenant contrôler l’équivalence d’un module reçu avec une référence locale. Il reconstruit le problème et vérifie la preuve avec Python et Wasmtime. [Protocole, mesures et essais de falsification](CERTIFICATS.md)

**Vérifier un calcul sur deux entiers de 32 bits.** Le fragment d’écart appris sur des octets a été transféré sur 32 bits, puis réutilisé pour synthétiser une règle d’alerte. Un destinataire vérifie les binaires sur les 2⁶⁴ entrées possibles par raisonnement symbolique. [Démonstration, contre-exemples et limites](VERIFICATION32.md)

**Porter un filtre existant.** Relai peut maintenant produire un module WebAssembly autonome à partir du comportement observé d’un filtre à deux entrées de 8 bits. Le porteur vérifie chaque binaire sur le domaine complet. Sur 24 opérations et traitements Pillow, 17 tiennent dans un module sans table exhaustive lorsque les bases précèdent leurs dérivés. [Commande, mesures et limites du portage](PORTAGE.md)

**Deuxième essai ajouté.** Un synthétiseur apprend maintenant à partir d’exemples numériques, extrait un calcul commun à plusieurs solutions et le transmet à un autre processus. Sur quatre tâches inédites construites autour de l’écart, le destinataire passe d’une solution exacte à quatre. Deux lots de tâches générées mettent aussi en évidence le coût d’une réutilisation systématique. [Méthode, résultats et commandes](TRANSFERT.md)

## Hypothèse et essai

Si le format décrit sans ambiguïté la règle « l’écart entre deux mesures dépasse dix », un encodeur Python et un interprète JavaScript devraient reproduire le prédicat de référence sur toutes les entrées possibles. Les deux mesures sont des octets synthétiques.

Depuis ce dossier, avec Python 3.11+ et Node.js 22+ (aucun paquet à installer) :

```bash
python3 src/main.py < examples/ecart.json | node src/receiver.mjs 12 27
python3 src/main.py < examples/ecart.json | node tests/check.mjs
python3 -m unittest discover -s tests -p test_main.py -v
```

La première commande affiche `1`. À la limite exacte, pour 12 et 22, la réponse vaut `0`. La deuxième commande vérifie l’exécution contre `Math.abs(x - y) > 10` et affiche `65536/65536`.

Pour lancer toute la suite avec `python3 -m unittest discover -s tests -v`, installer les dépendances de `requirements-proof.txt` et de `requirements-certificate.txt` dans un environnement virtuel. [Installation et commandes](CERTIFICATS.md)

## Contrat binaire v1

Une valeur et chaque champ du paquet occupent un octet entier non signé. Le transport livre un paquet complet, avec sa longueur. Le premier octet vaut 1 (version). Il est suivi de 1 à 254 instructions de trois octets chacune, dans l’ordre d’évaluation. Les registres 0 et 1 contiennent les deux entrées. L’instruction d’indice *i*, compté à partir de zéro, crée le registre *i* + 2. Le dernier registre est la sortie.

| Code | Champ A | Champ B | Valeur créée |
|---:|---|---|---|
| 0 | Valeur immédiate | Zéro obligatoire | A |
| 1 | Registre a | Registre b | max(0, a − b) en utilisant leurs valeurs |
| 2 | Registre a | Registre b | Minimum des deux valeurs |
| 3 | Registre a | Registre b | Maximum des deux valeurs |
| 4 | Registre a | Registre b | 1 si la valeur de a dépasse strictement celle de b, sinon 0 |

Le récepteur rejette toute version ou instruction inconnue, tout champ réservé non nul, toute référence à un registre non encore créé et toute longueur hors format. Il valide le graphe entier avant l’évaluation. Chaque instruction s’exécute une fois et peut réutiliser les résultats précédents. Les programmes terminent en au plus 254 instructions.

Pour la règle de l’essai, le paquet hexadécimal est `01 030001 020001 010203 000a00 040405`. Les deux premières instructions calculent le maximum et le minimum. La troisième en déduit l’écart. Les deux dernières introduisent le seuil 10 et comparent les valeurs. Le fichier JSON d’exemple est l’entrée de l’encodeur.

## Résultat et décision

Le test exhaustif a obtenu 65 536 accords sur 65 536. Le paquet occupe 16 octets, version comprise. La liste JSON des mêmes instructions, encodée en UTF-8 sans espaces ni saut de ligne, occupe 42 octets. La convention des opérations est partagée à l’avance dans les deux cas. Cette mesure porte uniquement sur la taille du message.

Ce prototype utilise deux composants logiciels déterministes. Il reste à établir si un modèle produit des programmes corrects plus facilement dans ce format, et si le coût d’apprentissage du protocole est amorti. Un numéro d’opération arbitraire peut lui coûter davantage en exemples qu’un nom qu’il connaît déjà.

**Comparaison entre modèles envisagée lors du premier essai.** Confier les mêmes règles inédites à deux familles de modèles, avec une interface Relai numérique puis une interface à opérations nommées sur le même interprète. Alterner l’ordre et repartir d’un contexte vierge. Compter les réussites au premier essai sur des entrées cachées, les corrections nécessaires et les tokens consommés, définition des outils incluse. Conserver l’interface numérique si elle réduit le coût à taux de réussite au moins égal.
