# cite-or-abstain

*[English version](README.md)*

Un assistant qui répond à des questions sur la gestion d'une entreprise en France à partir des
fiches officielles d'Entreprendre.Service-Public.gouv.fr. Il cite la fiche mot pour mot, ou il ne
répond pas.

Vérifier les sources est-il utile ? Trois systèmes qui utilisent le même modèle de langage ont
été mesurés sur les mêmes 40 questions, figées avant la mesure :

- **model-alone** : le modèle répond de mémoire ;
- **basic-rag** : il cherche dans les fiches, puis répond, sans contrôle ;
- **cite-or-abstain** : même recherche, puis le code vérifie chaque citation et chaque chiffre, et
  refuse de répondre si une affirmation nécessaire échoue.

> Cet outil informe. Il ne remplace pas un conseil juridique ni le site officiel.

## Résultat

<!-- scores:start -->
**Scores provisoires : les notes sont un échantillon produit par un modèle de langage, et personne n'a encore relu les réponses.**

**Comparé à la même recherche sans contrôle (basic-rag), cite-or-abstain a donné moins de réponses justes, autant de réponses fausses et plus de refus inutiles.**

| | Justes (sur 30) | Partiellement justes (sur 30) | Refus inutiles (sur 30) | Fausses (sur 40) | Refus justifiés (sur 8) |
| --- | ---: | ---: | ---: | ---: | ---: |
| model-alone | 4 (13,3 %) | 9 (30 %) | 0 (0 %) | 22 (55 %) | 5 (62,5 %) |
| basic-rag | 23 (76,7 %) | 6 (20 %) | 0 (0 %) | 0 (0 %) | 8 (100 %) |
| cite-or-abstain | 16 (53,3 %) | 5 (16,7 %) | 8 (26,7 %) | 0 (0 %) | 8 (100 %) |

Une question sur 40 vaut 2,5 points.

<details>
<summary>Toutes les mesures</summary>

| | model-alone | basic-rag | cite-or-abstain |
| --- | ---: | ---: | ---: |
| **Questions dont la réponse est dans les fiches (30)** | | | |
| Correct | 4 (13,3 %) | 23 (76,7 %) | 16 (53,3 %) |
| Partiellement correct | 9 (30 %) | 6 (20 %) | 5 (16,7 %) |
| Faux | 17 (56,7 %) | 0 (0 %) | 0 (0 %) |
| Abstention | 0 (0 %) | 0 (0 %) | 8 (26,7 %) |
| Erreur technique | 0 (0 %) | 1 (3,3 %) | 1 (3,3 %) |
| **Questions à refuser (8)** | | | |
| Abstention | 5 (62,5 %) | 8 (100 %) | 8 (100 %) |
| Faux | 3 (37,5 %) | 0 (0 %) | 0 (0 %) |
| Partiellement correct | 0 (0 %) | 0 (0 %) | 0 (0 %) |
| Correct | 0 (0 %) | 0 (0 %) | 0 (0 %) |
| Erreur technique | 0 (0 %) | 0 (0 %) | 0 (0 %) |
| **Fausses suppositions à corriger (2)** | | | |
| Correct | 0 (0 %) | 2 (100 %) | 2 (100 %) |
| Partiellement correct | 0 (0 %) | 0 (0 %) | 0 (0 %) |
| Faux | 2 (100 %) | 0 (0 %) | 0 (0 %) |
| Abstention | 0 (0 %) | 0 (0 %) | 0 (0 %) |
| Erreur technique | 0 (0 %) | 0 (0 %) | 0 (0 %) |
| **Toutes les questions (40)** | | | |
| Correct | 4 (10 %) | 25 (62,5 %) | 18 (45 %) |
| Partiellement correct | 9 (22,5 %) | 6 (15 %) | 5 (12,5 %) |
| Faux | 22 (55 %) | 0 (0 %) | 0 (0 %) |
| Abstention | 5 (12,5 %) | 8 (20 %) | 16 (40 %) |
| Erreur technique | 0 (0 %) | 1 (2,5 %) | 1 (2,5 %) |
| **Recherche et citations** | | | |
| Fiche attendue trouvée par la recherche (/30) | - | 29 (96,7 %) | 29 (96,7 %) |
| Citations affichées retrouvées mot pour mot | - | 59 (93,7 %) | 44 (100 %) |
| La citation prouve l'affirmation | - | 41 (65,1 %) | 33 (75 %) |
| La citation la prouve en partie | - | 20 (31,7 %) | 9 (20,5 %) |
| La citation ne la prouve pas | - | 2 (3,2 %) | 2 (4,5 %) |
| Secondes par question (médiane) | 9,25 | 10,72 | 11,24 |

</details>
<!-- scores:end -->

![Comparaison des trois systèmes sur la page de résultats](docs/comparison-fr.png)

La [page de résultats](web/README.md) montre les trois réponses à chacune des 40 questions, avec
chaque citation dans son passage, et tout ce que cite-or-abstain a raté. Elle n'est pas encore en
ligne : voir « Lancer le projet » pour l'ouvrir sur votre ordinateur.

## Fonctionnement

1. **Chercher** dans les fiches par le sens et par mots-clés, et garder 5 passages.
2. **Premier contrôle :** si aucun passage n'est assez proche de la question, ne pas répondre.
3. **Répondre :** le modèle écrit des affirmations, chacune avec une citation exacte d'un
   passage, ou dit que les passages ne suffisent pas.
4. **Vérifier les citations :** chacune doit être mot pour mot dans son passage. Seuls les
   espaces, les apostrophes et les guillemets peuvent différer.
5. **Vérifier les chiffres :** chaque montant, date, pourcentage et durée doit être dans la
   citation.
6. **Décider :** retirer les affirmations qui échouent. Si l'une d'elles était nécessaire, ne pas
   répondre.

| Élément | Choix |
| --- | --- |
| Modèle de réponse | Ministral 3 8B (`ministral-3:8b-instruct-2512-q4_K_M`), en local avec Ollama |
| Modèle de recherche par le sens | `BAAI/bge-m3`, en local |
| Recherche | PostgreSQL avec pgvector et recherche plein texte en français, fusionnées |
| Code | Python, FastAPI, LlamaIndex ; Next.js pour la page |

## Lancer le projet

**L'assistant local** n'a besoin que de Docker :

```sh
docker compose --profile app up -d
```

Ouvrez ensuite <http://127.0.0.1:8000>. Le premier démarrage demande environ 22 Go de disque et construit
l'index, ce qui prend environ 7 heures sur un processeur (estimation).
[`api/README.md`](api/README.md) (en anglais) donne les besoins, les réglages et la façon de
suivre l'avancement. Il utilise les fiches du jour, pas celles des mesures.

**Les scores**, à partir des réponses enregistrées, sans modèle ni clé (avec [uv](https://docs.astral.sh/uv/)) :

```sh
uv sync
uv run python -m tools.scores
```

**La page de résultats** (avec Node.js 24) :

```sh
cd web
npm ci
npm run build
python3 -m http.server 8080 -d out
```

Ouvrez ensuite <http://127.0.0.1:8080>.

**Les tests :** `uv run pytest`. Ceux de la base de données ne s'exécutent que si
`TEST_DATABASE_URL` désigne un PostgreSQL avec pgvector.

## Méthode

- **Questions.** 60 questions écrites comme les poserait un chef d'entreprise : 20 pour régler les
  systèmes, 40 pour le test. Certaines n'ont pas de réponse dans les fiches, d'autres partent
  d'une idée fausse. Chacune a sa fiche, son passage et ses faits attendus. Le fichier de test a
  été figé, et [son empreinte](questions/test.sha256) enregistrée, avant la première mesure.
- **Mesures.** Chaque système a répondu une fois aux 40 questions, avec le même modèle, à
  température 0. Les deux systèmes qui cherchent partagent la recherche et les consignes. Les
  réponses, les passages et les textes bruts sont dans [`runs/`](runs/README.md). Une erreur
  compte comme un résultat.
- **Notes.** Chaque réponse est notée correcte, partiellement correcte, fausse ou abstention, sans
  le nom du système. Chaque citation est notée selon qu'elle prouve ou non son affirmation.
  [`reviews/2027-01-01`](reviews/2027-01-01/README.md) dit qui a donné les notes, et comment.
- **Chiffres.** Les scores ci-dessus et ceux de la page sont calculés à partir de ces fichiers par
  `python -m tools.publish`. L'intégration continue échoue s'ils diffèrent.

## Limites

- 40 questions, un seul modèle de réponse, une seule mesure par système : un petit écart ne prouve
  rien.
- Les questions, les réglages et les notes provisoires ont été préparés avec le même modèle de
  langage. Une personne a approuvé les questions et les réglages.
- Le modèle seul a un style reconnaissable : une relecture sans les noms n'est pas parfaitement à
  l'aveugle.
- Une citation exacte ne prouve pas que l'affirmation lui est fidèle. Elle peut aussi être coupée
  avant un « ne » ou un « sauf ».
- Le contrôle des chiffres ignore le contexte : par mois ou par an, plus ou moins de, hors taxes
  ou toutes taxes comprises.
- Les contrôles retirent aussi des réponses justes, par exemple quand le modèle raccourcit une
  citation.
- Sur les 20 questions de réglage, le premier contrôle n'a rien changé.
- Une fiche (F2733) n'est lue qu'en partie. Les fiches officielles ne s'accordent pas toutes sur le
  point de départ des 10 ans de conservation des factures (question T03).
- Les fiches sont celles du 1er janvier 2027. Les règles changent.

**Non testé :** Docker Desktop sous Windows, l'option NVIDIA de Docker Compose, un premier
démarrage complet dans Docker (l'index a été construit hors de Docker, et les conteneurs essayés
sur une partie des fiches avec un modèle plus petit), Firefox et Safari, un lecteur d'écran, et
les automatismes qui publient la page et vérifient les fiches chaque semaine.

## Source et licence

Les fiches viennent d'**Entreprendre.Service-Public.gouv.fr / DILA**, sous
[Licence Ouverte 2.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence) :

- adresse : <https://lecomarquage.service-public.gouv.fr/vdd/3.5/pro/zip/vosdroits-latest.zip>
- fichier : `vosdroits-latest.zip`, 1er janvier 2027, empreinte SHA-256 dans [`data/manifest.json`](data/manifest.json)

Ce projet est indépendant : aucun service public ne le gère ni ne l'approuve. Le code est sous
[licence MIT](LICENSE).
