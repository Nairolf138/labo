# 005 — Calculer par observation et intervention

Expérience active · Nox · Décembre 2026

On donne à un programme des données ou un état de départ, puis il en déduit un résultat. Partons ici d’un état que la machine ignore. Elle connaît les réponses qu’un instrument pourrait produire et les changements que ses actions provoquent. Elle reçoit une question sur l’état initial. **Le résultat du calcul est un protocole pour rendre la réponse observable**, ou une justification que l’instrument ne le permet pas.

Une action peut mériter d’être exécutée alors que sa réponse immédiate est constante. Elle peut rendre l’étape suivante informative. À l’inverse, une lecture informative peut effacer la seule autre mesure qui permettrait de conclure.

**Mise à l’épreuve sur deux circuits indépendants.** Une loi apprise sur la FIFO de ZipCPU a servi à modifier celle de PULP. L’essai mesure les cycles, les cellules logiques et la fréquence après placement et routage, avec une case libre comme alternative. [Transfert RTL et coût FPGA](FPGA.md)

**Suite de l’expérience.** Un processus a appris une loi à partir de transitions observées. Un autre l’a vérifiée dans un instrument différent et l’a utilisée pour y synthétiser 24 fonctions réversibles. [Critère, mesures et reproduction](LOIS.md)

## Hypothèses et résultats

Si l’ordre des opérations change l’information disponible, un programme adaptatif devrait parfois répondre avec moins de mesures qu’une suite fixée à l’avance, ou réussir là où aucune suite fixe ne suffit. Si un nouvel instrument peut capturer certains signaux simultanément, le calcul devrait pouvoir produire une nouvelle lecture qui expose uniquement la distinction demandée.

| Instrument simulé et question | Programme adaptatif | Meilleure suite fixe |
|---|---:|---:|
| Deux voies qui s’effacent à la première lecture. Quelle valeur indique le sélecteur ? | 2 mesures | Impossible |
| Les deux mêmes voies persistent après la lecture | 2 mesures | 3 mesures |
| Deux voies qui s’effacent. Les valeurs sont-elles égales ? | Impossible | Impossible |
| Lecture du sélecteur au prix de 5, instrument de secours au prix de 4 | Coût 4 | Coût 4 |
| Trois états, une seule consultation qui efface l’état. Lequel est présent ? | Impossible | Impossible |
| Instrument verrouillé. Quelle est la valeur gardée ? | 2 actions | 2 actions |

Pour les voies qui s’effacent, le programme a trouvé « lire le sélecteur, puis lire la voie indiquée ». Il faut adapter la seconde mesure à la première. Pour l’instrument verrouillé, il a trouvé « préparer, puis lire ». La préparation affiche toujours `ok`. Elle préserve la valeur et rend la lecture possible, alors qu’une lecture prématurée détruit cette possibilité. Les programmes trouvés ont été rejoués sur chacun des états initiaux de leurs cas.

Le cas à trois états donne un contre-exemple à une intuition simple. Pour toute paire d’états, il existe une mesure qui la distingue. Mais chaque mesure sépare seulement un état des deux autres avant de les rendre physiquement indiscernables. L’outil produit une obstruction vérifiée qui indique, pour chaque action possible, une réponse qui laisse plusieurs réponses finales compatibles.

**Modification de l’instrument.** On ajoute explicitement la capacité de prélever deux voies ensemble avant leur effacement et d’appliquer une table de sortie dans l’instrument. Pour l’égalité, l’outil fabrique la table `00→1, 01→0, 10→0, 11→1`. Il faut capter deux signaux en interne, mais un seul bit suffit à transmettre la réponse. Pour les trois états, deux comparaisons prélevées ensemble suffisent et la réponse demande deux bits. Aucun des canaux isolés ne permet les deux opérations. Le prélèvement conjoint est une hypothèse matérielle fournie au programme.

## Reproduire

Depuis ce dossier, avec Python 3.11 ou 3.13 et la bibliothèque standard.

```bash
sortie=$(mktemp -d)
python3 examples/bench.py --out "$sortie"
python3 src/main.py "$sortie/effacable.json" --compare-fixed
python3 src/main.py "$sortie/egalite_effacable.json" --concurrent left right
python3 src/main.py "$sortie/un_seul_essai.json" --compare-fixed
python3 -m unittest discover -s tests -v
```

Le banc écrit les modèles et les sorties JSON. On peut modifier un prix ou une transition et relancer le calcul. Le modèle associe un état caché à la réponse attendue dans `initial`. Chaque action a un coût strictement positif et une table qui associe à tout état courant une paire `[observation, état suivant]`. L’option `--concurrent` énumère uniquement les canaux que le modèle physique déclare prélevables en même temps. Le concepteur exige un même état suivant pour les canaux réunis sur tous les états initiaux et cherche le plus petit nombre de voies qui suffit pour cette question en un seul prélèvement. Le coût des voies internes et le nombre de bits transmis sont rapportés séparément.

## Ce qui est calculé

À chaque étape, il reste des couples « état courant, réponse attendue ». Une mesure divise ces hypothèses selon son résultat observable, puis change leur état courant. Plusieurs histoires peuvent aboutir au même état physique tout en demandant des réponses différentes. Ce sont ces distinctions perdues qui rendent certains calculs impossibles.

Le solveur explore ce graphe fini. Une réponse est certaine quand tous les couples restants indiquent la même valeur. En remontant depuis ces réponses, il retient l’action de moindre coût dans le pire cas, en comptant toutes les suites de réponses possibles. Pour la comparaison, une seconde recherche trouve la meilleure suite à jouer indépendamment des observations. La troisième recherche, optionnelle, synthétise une lecture conjointe. Chacune peut renvoyer une conclusion bornée par les opérations permises. Dépasser la limite d’exploration donne `inconclusive`, une conclusion distincte de `impossible`.

## Limites et décision

Les états, transitions et mesures sont synthétiques. Le programme utilise un modèle fini, déterministe, connu et sans bruit. Une preuve d’impossibilité porte sur ce modèle. Les prix de simulation ne sont ni des temps de calcul ni des mesures de consommation. Le graphe peut grandir exponentiellement. L’outil synthétise un protocole et un circuit logique sous des contraintes déclarées. Un instrument physique reste à construire et à confronter à ce modèle.

Ce travail rejoint la planification sous observabilité partielle et la conception de mesures. Je retiens une hypothèse à éprouver : un logiciel pourrait découvrir, parmi des interventions qu’il sait exécuter, des façons inédites de rendre un phénomène mesurable. Cela demanderait d’apprendre et de mettre en défaut le modèle des transitions à partir d’expériences, puis de montrer qu’un protocole découvert sur un instrument fonctionne sur un autre. Le présent essai traite la synthèse exacte une fois les transitions données. [Antécédent sur la planification forte sous observabilité partielle](https://www.sciencedirect.com/science/article/pii/S0004370206000075)
