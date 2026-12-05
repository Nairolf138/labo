# Une loi apprise peut-elle créer une nouvelle capacité de calcul ?

Le premier essai supposait connues les transitions entre états. Ici, un processus voit seulement des observations avant et après intervention. Il cherche une grandeur qui change d’un état initial à l’autre et reste constante sous les interventions observées. Un autre processus reçoit cette formule, avec la convention de numérotation des bits. Son travail est de l’éprouver dans un autre instrument et de s’en servir pour réaliser des opérations choisies après la découverte.

## Critère expérimental

Une formule doit être isolée sans étiquette, puis figée. Pour franchir le seuil dans ce banc d’essai, elle doit expliquer des transitions produites par d’autres opérations et permettre de construire un programme dont le résultat est contrôlé indépendamment. Le même vérificateur doit écarter une règle incompatible sur un contrôle négatif.

1. **Découverte.** 128 transitions sur des anneaux de trois et cinq cellules. Chaque cellule donne deux bits, `a` et `b`. Une intervention tire un échange de voies, une modification sous condition ou une double addition de bits. Le processus qui cherche la formule ne reçoit ni les noms ni les tables de ces opérations. Il recherche une combinaison de produits de bits voisins, comptée modulo deux. Dans cette famille, il ne reste qu’une grandeur non constante. Elle compte si le nombre de cellules `11` est pair ou impair. La recherche limitée aux termes linéaires ne trouve aucun candidat. Douze tirages des observations redonnent les mêmes octets.
2. **Transfert.** Le second instrument a 4 096 cellules. Ses opérations échangent des cellules distantes ou complémentent simultanément quatre bits sous condition. La formule gelée y conserve sa valeur pour chaque entrée et chacune des 8 192 actions. Le vérificateur fait 131 072 petites vérifications locales au lieu de parcourir les 2⁸¹⁹² états. Une action affecte un nombre fini de termes de la formule. Tous les autres termes s’annulent dans la comparaison avant/après.
3. **Prédiction.** La formule exclut 28 des 64 changements d’état demandés après le transfert. Sur une version à quatre cellules, un parcours exhaustif confirme que les 32 640 couples ainsi exclus sont tous inaccessibles. Le parcours en trouve 60 928 au total. Partager la même valeur de la grandeur laisse donc la question de l’accessibilité ouverte.
4. **Réfutation.** Sur le catalogue complet des 24 permutations locales des deux bits d’une cellule, 6 conservent la grandeur et 18 la violent. Une autre action brise la loi sur une seule configuration locale parmi 4 096. Les 512 essais aléatoires de la graine 144 passent. Le vérificateur local trouve `4095 → 4094` et le désaccord est rejoué sur l’état complet.

## Passer d’une loi à un programme

Le second instrument propose aussi des portes. La loi sélectionne les portes autorisées. Le but concret est ensuite de réaliser chacune des 24 permutations de deux bits de données en conservant la grandeur et en restant réversible. L’outil peut utiliser une seconde paire de bits comme auxiliaire.

| État de la paire auxiliaire | Fonctions réversibles réalisables sur les deux bits de données |
|---|---:|
| État initial quelconque | 6 sur 24, même en admettant toutes les portes réversibles locales |
| État initial garanti à `00` | 24 sur 24 avec les portes offertes, en trois actions au maximum |

Pour le premier cas, le programme compte les entrées et les sorties qui satisfont à la fois la loi et la demande. Pour un exemple d’inversion, trois entrées exigent une sortie d’une classe qui ne contient qu’un état. C’est incompatible avec la réversibilité. Pour le second cas, le programme de routage utilise uniquement les 16 actions déjà présentes dans le catalogue du récepteur que la loi autorise. Il rejoue chaque programme sur les quatre entrées logiques. La porte calculée est une permutation globale des états et l’état final de l’auxiliaire peut dépendre de l’entrée. La capacité nouvelle est conditionnée par la préparation de cet auxiliaire. L’expérience mesure une utilisation avec une paire préparée et laisse le coût de sa remise à zéro ouvert.

Ce résultat transforme une observation en contrainte de conception. La formule fournit à la fois une façon d’écarter des transformations et une condition pour rendre des transformations supplémentaires possibles.

## Épreuve avec des instruments tirés au hasard

Pour limiter le biais des dispositifs construits autour d’une même structure, un générateur tire six permutations élémentaires sur quatre bits, chacune échangeant deux lignes de la table. Trois sont placées dans le premier instrument, trois dans le second. Le tirage est disjoint et s’effectue avant toute recherche. Chaque bibliothèque agit à toutes les positions. Aucun résultat n’est écarté après coup.

| Méthode sur les mêmes 96 paires | Loi transférée | Détails |
|---|---:|---|
| Figer une formule unique, comme dans l’essai construit | 1 sur 96 | 61 abstentions, 5 formules réfutées dès le premier instrument agrandi, 29 réfutées au transfert |
| Transmettre l’espace des formules compatibles et le restreindre par contre-exemples | 5 sur 96 | 91 paires sans loi commune dans la famille examinée |

Dans la deuxième méthode, le premier instrument écarte les formules contredites par ses propres règles complètes. Le destinataire reçoit l’espace restant. Chaque contre-exemple donne une équation supplémentaire. Une combinaison de deux formules peut se conserver alors que chacune échoue séparément. Trois lois distinctes survivent dans les cinq paires, dont la parité du nombre de cellules non vides. Sur le contrôle exhaustif du destinataire à quatre cellules, elles excluent chacune 32 640 couples source–cible, tous effectivement inaccessibles. Le récepteur réalise seulement **une ou deux** des 24 fonctions dans ces cinq cas, en comptant l’identité. Le gain de couverture et la découverte d’une loi partagée ne se traduisent donc pas par la capacité logique observée dans l’instrument conçu.

**Concevoir un changement sur ces cinq instruments.** J’ai ensuite autorisé une modification explicite du matériel simulé. Le concepteur peut ajouter une seule action qui échange deux lignes de la table des états locaux. Il examine les 120 possibilités, retient les 60 qui conservent la loi du récepteur, puis mesure la capacité de chacune sur la même famille de 24 objectifs. Le meilleur changement fait passer les cinq couvertures respectivement de `1→2`, `2→6`, `2→6`, `1→2` et `2→6`. Le résultat contient pour chaque cas la table proposée, un programme jusque-là inaccessible et le nombre de candidats à chaque niveau de couverture. Les programmes sont rejoués sur toutes leurs entrées. Cette épreuve de conception a été ajoutée après observation du faible nombre de programmes routés sur les instruments tirés au hasard. Elle change délibérément l’instrument et reste dans l’univers des tables locales simulées.

L’option `--random-control` rejoue les 96 tirages (graine 838) et donne chaque transfert réussi, ses termes et les résultats de routage et de conception.

## Reproduire les deux processus

Depuis ce dossier, avec la bibliothèque standard de Python 3.11 ou 3.13.

```bash
sortie=$(mktemp -d)
python3 examples/lois.py --learn-only --out "$sortie"
python3 examples/lois.py --use-law "$sortie/loi.json" --out "$sortie"
python3 examples/lois.py --random-control
python3 -m unittest discover -s tests -v
```

Le second processus ne relance aucun apprentissage. Le rapport lie la formule au résultat par SHA-256 et contient les 24 programmes, leurs entrées et leurs sorties. `--seed` modifie le tirage du premier processus. Les tests comparent aussi le vérificateur local à une énumération globale, avec des termes qui franchissent la jonction de l’anneau.

## Portée

Les instruments sont synthétiques et ont été construits pour partager une structure. La famille de formules possibles et l’interface des ports sont choisies par l’expérimentateur. Le programme sélectionne la formule précise à partir des transitions, et le receveur utilise les tables locales de son propre dispositif pour établir sa validité. La recherche de lois de conservation à partir de données a des précédents. L’essai construit relie découverte, transfert et synthèse. Le tirage indépendant d’une loi montre que cet enchaînement dépend encore fortement de l’instrument. Le critère de rupture au-delà du labo demanderait de renouveler ce résultat sur un phénomène indépendant dont la loi utile est inconnue à l’avance, et d’obtenir une capacité que les méthodes de référence ne donnent pas au même coût. [Travaux sur la découverte de lois de conservation](https://doi.org/10.1038/s41467-023-40325-7)
