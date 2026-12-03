# Relai apprend à transmettre un calcul qu’il a découvert

Le premier prototype transmettait une règle écrite à la main. Dans ce deuxième essai, le système reçoit des exemples numériques, construit ses propres solutions et en extrait un fragment commun. Un autre processus reçoit les octets du fragment et peut l’appliquer à de nouveaux arguments pendant sa propre recherche.

**Hypothèse.** Si un fragment capture une régularité commune à plusieurs problèmes, un destinataire devrait résoudre davantage de tâches apparentées sous un même plafond de recherche. Le coût de l’ajouter à son répertoire devrait aussi se voir sur des tâches étrangères à cette régularité.

## Reproduire et réutiliser

Depuis le dossier de l’expérience, avec Node.js 22 ou plus récent, la première commande rejoue apprentissage, comparaisons et vérification exhaustive. La deuxième donne les observations par tâche, dont les contre-exemples. La troisième fait circuler le fragment entre deux processus indépendants.

```bash
node transfer.mjs bench
node transfer.mjs bench --json
node transfer.mjs learn | node transfer.mjs receive
```

Pour soumettre ses propres observations, chaque triplet contient deux entrées et la sortie voulue, toutes entre 0 et 255. Cet exemple demande au destinataire de synthétiser un programme, puis l’exécute sur des valeurs qu’il n’a pas vues. Il affiche `54`.

```bash
node transfer.mjs learn > fragment.relai
echo '{"examples":[[0,0,0],[1,0,1],[0,2,2],[4,10,6],[10,4,6]]}' |
  node src/solve.mjs fragment.relai | node src/receiver.mjs 73 127
```

L’argument du fragment est facultatif. Le champ facultatif `literals` fournit des constantes d’un octet et `budget` limite le nombre de candidats (4 000 par défaut). Le solveur écrit sur sa sortie standard le premier programme compatible avec les exemples. Dans le banc d’essai, un oracle indépendant en vérifie ensuite chaque entrée possible. Pour une tâche apportée par l’utilisateur, les exemples seuls peuvent admettre plusieurs réponses différentes.

## Ce que les deux processus apprennent

1. **Synthèse.** L’émetteur reçoit les sorties de trois règles sur un échantillon de paires d’octets. Il connaît les deux entrées, la constante 83 et les opérations de Relai v1. Il énumère des expressions par nombre croissant d’applications et garde une expression par vecteur de sorties observé. L’oracle exhaustif juge uniquement la première réponse proposée, sans donner de seconde tentative.
2. **Extraction.** Deux programmes passent la vérification exhaustive dans la limite de 30 000 candidats chacun. Ils calculent respectivement un écart plafonné à 83 et un écart avec plancher à 83. La tâche d’excès au-delà de 83 épuise son budget. L’émetteur cherche des sous-expressions internes identiques dans les programmes certifiés. Il retient celle qui maximise le nombre de solutions distinctes concernées multiplié par le nombre d’instructions économisées en la comptant comme une opération.
3. **Transmission.** Le fragment retenu est `01 010001 010100 030203`, soit dix octets. Il calcule les deux différences orientées par soustraction saturée, puis leur maximum. C’est exactement l’écart absolu. Le récepteur valide le paquet et ajoute cette fonction binaire à sa recherche. Il peut l’appliquer plusieurs fois, y compris au résultat d’un autre calcul. Il développe ensuite le programme en instructions v1, ce qui le rend exécutable par le récepteur d’origine.
4. **Sélection facultative.** Un filtre examine si deux paires différentes ayant la même valeur de fragment demandent des réponses différentes. Dès qu’il observe un conflit, il écarte le fragment. Pour l’accepter, il exige au moins une valeur partagée par deux paires distinctes. Cette règle teste si la réponse pourrait dépendre du seul fragment. Elle risque donc d’écarter un fragment utile en combinaison avec une des entrées.

## Comparaisons mesurées

Les quatre tâches apparentées et les quatre tâches témoins ont été choisies à la main. Toutes les conditions reçoivent les mêmes exemples et la même constante par tâche. Les échantillons comprennent une grille de valeurs limites et 32 paires pseudo-aléatoires. Trois graines d’échantillonnage (17, 43, 101) donnent le même paquet et les mêmes scores sur ces huit tâches.

Le tableau donne les résultats pour la graine 17. Chaque réussite exige un accord sur les 65 536 paires possibles. Le plafond est de 4 000 candidats et 4 000 applications d’instructions élémentaires par exemple. Une invocation du fragment appris compte pour trois instructions, et le coût du filtre est débité. Le nombre d’opérations indiqué totalise la recherche et le filtrage sur les tâches de la colonne. L’extraction, la gestion des structures en mémoire, la compilation et la certification exhaustive sont hors de ce compteur. Le rapport JSON comprend aussi une comparaison plafonnée uniquement en candidats.

| Répertoire du destinataire | Octets transmis | Tâches apparentées | Opérations | Tâches témoins | Opérations |
|---|---:|---:|---:|---:|---:|
| Initial | 0 | 1/4 | 879 021 | 4/4 | 36 843 |
| Avec le fragment appris | 10 | 4/4 | 91 827 | 4/4 | 73 887 |
| Avec un fragment témoin de même longueur | 10 | 1/4 | 882 156 | 4/4 | 76 722 |
| Avec les deux solutions d’apprentissage entières | 32 | 3/4 | 436 110 | 4/4 | 173 823 |
| Avec le fragment appris et le filtre | 10 | 3/4 | 313 056 | 4/4 | 36 987 |

Le témoin encode la partie positive de `min(x, 83) − y`. La comparaison avec les deux solutions entières accorde au destinataire les deux opérations supplémentaires. Le fragment appris est particulièrement utile pour l’écart entre *x* et l’écart déjà calculé. Le filtre le rejette ici parce que le résultat dépend aussi de *x*.

L’apprentissage initial a coûté 4 926 825 applications élémentaires à la graine 17, tentative infructueuse comprise. Sur le seul lot de quatre tâches apparentées, l’économie de recherche du destinataire est de 787 194 opérations. Une seule utilisation de ce lot ne rembourse donc pas le coût initial.

## Épreuve sur des tâches générées

Un générateur tire des graphes de trois à six instructions dans le vocabulaire d’origine. Il conserve ceux qui dépendent des deux entrées et dont les sorties sur une grille de 36 paires sont distinctes au sein du lot. La sélection des tâches est indépendante des résultats du solveur. Le premier lot a servi à constater le coût de la réutilisation systématique. Le filtre a ensuite été défini, puis évalué sur un deuxième tirage avec une autre graine. Les deux lots partagent le même générateur.

| Mode | Lot exploratoire, graine 2026 | Opérations | Second tirage, graine 7817 | Opérations |
|---|---:|---:|---:|---:|
| Sans transfert | 28/32 | 2 056 185 | 26/32 | 3 180 222 |
| Fragment systématique | 26/32 | 3 124 251 | 22/32 | 4 065 066 |
| Fragment sélectif | 28/32 | 2 057 076 | 26/32 | 3 180 657 |

Le filtre a écarté le fragment sur chacune des tâches générées. Il retrouve le taux de réussite initial au prix de quelques vérifications supplémentaires. Dans le premier lot, chaque mode propose pour une tâche un programme qui satisfait les exemples mais échoue à la certification. Le rapport donne la première paire qui le contredit.

## Portée et prochaine décision

Il s’agit de deux agents de synthèse symbolique utilisant le même algorithme, sur des données locales et synthétiques. Le choix du domaine d’apprentissage favorise explicitement la découverte de l’écart. La comparaison entre familles de LLM et l’effet des noms d’opérations restent ouverts. Cette démarche s’inscrit dans les travaux sur l’apprentissage de bibliothèques de programmes, notamment [DreamCoder](https://arxiv.org/abs/2006.08381).

La prochaine expérience devrait confronter plusieurs fragments concurrents à un flux de tâches dont la famille change, avec un budget global comprenant leur acquisition. Le critère de décision sera le nombre de programmes certifiés sur l’ensemble du flux. Le cas de l’écart composé avec *x* fournit un test précis pour améliorer la sélection.
