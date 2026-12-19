# DocuMind AI

**Numérisation et analyse intelligente de documents administratifs**

[![Tests](https://github.com/wiamtalbi2002-coder/documind-ai/actions/workflows/tests.yml/badge.svg)](https://github.com/wiamtalbi2002-coder/documind-ai/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/Python-3.10-blue)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688)
![Streamlit](https://img.shields.io/badge/Interface-Streamlit-FF4B4B)
![PostgreSQL](https://img.shields.io/badge/Base-PostgreSQL%2016-336791)

DocuMind AI lit un document (PDF, scan ou photo), reconnaît son type parmi **32 catégories**, extrait ses informations clés, vérifie leur cohérence avec des **contrôles métier**, puis laisse l'utilisateur corriger et valider avant l'export en CSV ou JSON.

> Projet du module *Développement d'application IA* — EMSI Marrakech, 5e année IA & Data Science.

---

## Fonctionnalités

- **Import** de PDF natifs, de scans et de photos (PNG, JPG, TIFF, BMP, WEBP)
- **OCR** : texte natif des PDF avec PyMuPDF, sinon Tesseract (français et anglais) avec score de confiance
- **Classification par IA** (Google Gemini) parmi 32 catégories, avec justification et score de confiance
- **Secours par mots-clés** : si l'IA est indisponible, la classification continue
- **Extraction des champs** propres à chaque catégorie, au format JSON imposé à l'IA
- **Contrôles métier** : HT + TVA = TTC, ICE à 15 chiffres, brut − retenues = net, solde bancaire, validité d'un devis, pièce d'identité expirée…
- **Vérification humaine** : aperçu du document original à côté des champs, corrections enregistrées, validation refusée si un contrôle échoue
- **Export** CSV / JSON, par document ou par catégorie
- **Historique** des traitements et des corrections
- **Tableau de bord** : volumes, temps de traitement, taux de secours, taux de correction
- **Automatisation n8n** : formulaire de dépôt et tri automatique des documents à vérifier
- **Assistant documentaire (RAG)** : questions en langage naturel sur l'ensemble des documents, réponses avec sources
- **Import en lot** : plusieurs fichiers d'un coup, récapitulatif, documents à vérifier en premier
- **Surlignage des valeurs** sur l'aperçu du document (PDF natif ou OCR), avec alerte si une valeur n'est pas retrouvée
- **Apprentissage par les corrections** : les documents validés guident les extractions suivantes (few-shot)

## Architecture

```mermaid
flowchart LR
    U([Utilisateur]) --> S[Interface Streamlit]
    F([Formulaire n8n]) --> N[Workflow n8n]
    S --> A[API FastAPI]
    N --> A
    A --> O[Lecture du texte<br/>PyMuPDF + Tesseract]
    O --> C[Classification<br/>Gemini + mots-clés]
    C --> E[Extraction des champs<br/>Gemini]
    E --> V[Contrôles métier]
    V --> DB[(PostgreSQL)]
    K[[Catalogue des<br/>32 catégories]] -.-> C
    K -.-> E
    K -.-> V
    S --> R[Assistant RAG<br/>pgvector + Gemini]
    DB -.-> R
```

Tout est piloté par un **catalogue unique** (`backend/app/categories.py`) : description pour l'IA, champs à extraire, mots-clés de secours et contrôles métier. Ajouter une catégorie revient à ajouter une entrée dans ce fichier.

## Les 32 catégories

| Famille | Catégories |
|---|---|
| Finance et achats | Facture, Devis, Bon de commande, Bon de livraison, Reçu / ticket de caisse, Facture eau / électricité / télécom, Relevé bancaire |
| RH et administratif | Attestation, Bulletin de paie, Contrat, Formulaire, Courrier / e-mail |
| Éducation | Relevé de notes / diplôme |
| Documents sensibles | Pièce d'identité, Document médical |
| Fiscalité, véhicule et juridique | Avis d'imposition, Carte grise, Acte juridique |
| Travail et déplacements | Note de frais, Ordre de mission, Billet / réservation de voyage, Planning / emploi du temps |
| Logement, assurance et paiements | Quittance de loyer, Assurance, Virement / avis de paiement |
| Savoirs et communication | CV / candidature, Compte rendu / PV de réunion, Cours / guide / formation, Article / presse, Rapport / étude / mémoire, Notice / fiche technique |
| Autre | Uniquement si aucune catégorie ne convient (recette, poème…) |

## Résultats

Évaluation sur un jeu de test **fictif** (`data/ground_truth`), scripts dans `evaluation/`.

### Classification — 110 documents, 32 catégories

| Méthode | Ensemble | Documents « pièges » (15) |
|---|---|---|
| **IA (Gemini)** | **100 %** | **100 %** |
| Mots-clés | 90 % | 26,7 % |

Les documents pièges (facture en anglais ou en espagnol, article qui parle de facturation, e-mail qui mentionne une facture…) montrent l'apport de l'IA : les mots-clés s'y trompent, l'IA non. Temps moyen de classification : 1,2 s.

### Extraction des champs — 354 champs, 51 documents

| Indicateur | Résultat |
|---|---|
| Champs corrects | **98 %** |
| Documents entièrement corrects | 88 % |
| PDF natifs / scans / photos | 98,9 % / 95,2 % / 94,6 % |

Les erreurs restantes viennent surtout de l'**OCR sur des photos bruitées** : c'est pourquoi l'écran de vérification affiche l'original à côté des champs.

> Les documents de test sont générés par l'équipe : ces scores ne garantissent pas les mêmes résultats sur de vrais documents.

### Apprentissage par les corrections — 60 documents, 389 champs

Les documents validés par un utilisateur servent d'exemples, et ses corrections de conventions, pour les documents suivants du même type (*few-shot learning*, sans réentraînement ; désactivé pour les catégories sensibles). Mesure « leave-one-out » (`evaluation/evaluate_feedback.py`) :

| | Sans apprentissage | Avec apprentissage |
|---|---|---|
| Champs corrects | 97,7 % | **99,7 %** |
| Erreurs | 9 | **1** |
| Documents améliorés / dégradés | — | **8 / 0** |

## Assistant documentaire (RAG)

L'onglet **Assistant** répond en langage naturel aux questions sur l'ensemble des documents, en citant ses sources.

1. **Indexation** : à l'import, chaque document est découpé en morceaux d'environ 900 caractères, plus une « fiche » qui résume sa catégorie et ses champs. Chaque morceau est transformé en vecteur (embedding Gemini, 768 dimensions) et stocké dans PostgreSQL avec **pgvector**.
2. **Recherche** : la question est transformée en vecteur ; les 6 morceaux les plus proches sont retrouvés par distance cosinus.
3. **Réponse** : Gemini répond **uniquement à partir de ces extraits**, cite les documents utilisés et dit clairement quand l'information n'y est pas.

Exemple : « Quel est le montant TTC du devis de Sahara Informatique ? » → « 18 480,00 DH », avec le document source.
## Technologies

| Rôle | Outils |
|---|---|
| API | FastAPI, SQLAlchemy 2, Pydantic |
| Interface | Streamlit, Altair |
| Base de données | PostgreSQL 16 (Docker) |
| OCR | PyMuPDF, Tesseract |
| IA | Google Gemini (sortie JSON structurée, modèles de secours), embeddings Gemini + pgvector (RAG) |
| Automatisation | n8n (Docker) |
| Qualité | pytest, GitHub Actions |

## Démarrage rapide

Guide complet : **[INSTALLATION.md](INSTALLATION.md)**.

```powershell
git clone https://github.com/wiamtalbi2002-coder/documind-ai.git
cd documind-ai
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
pip install streamlit requests pandas altair
Copy-Item .env.example .env      # puis renseigner GEMINI_API_KEY
docker compose up -d
```

Terminal 1 (API) : `cd backend` puis `uvicorn app.main:app --reload --host 0.0.0.0`
Terminal 2 (interface) : `streamlit run frontend\app.py`

Au premier lancement, l'interface propose de **créer le compte administrateur** ; les documents déjà importés lui sont attribués. Ajoutez `JWT_SECRET` dans `.env` (voir [Authentification](#authentification-et-rôles)).

| Service | Adresse |
|---|---|
| Interface | http://localhost:8501 |
| API et documentation | http://localhost:8000/docs |
| n8n | http://localhost:5678 |

## Routes de l'API

Toutes les routes demandent un jeton (`Authorization: Bearer ...`) ou une clé d'API (`X-API-Key`), sauf `/health`, `/categories` et les routes de connexion.

| Méthode | Route | Rôle |
|---|---|---|
| GET | `/health` | État de l'API |
| GET | `/categories` | Catalogue des catégories et de leurs champs |
| GET / POST | `/auth/setup-status`, `/auth/setup` | Premier lancement : création du compte administrateur |
| POST | `/auth/token` | Connexion (identifiant + mot de passe) → jeton JWT |
| GET | `/auth/me` | Compte connecté |
| POST | `/auth/password` | Changer son mot de passe |
| GET / POST / PATCH | `/users`, `/users/{id}` | Gestion des comptes (administrateur) |
| POST | `/users/{id}/api-key` | Clé d'API d'un compte de service (n8n) |
| GET | `/audit` | Journal d'audit (administrateur) |
| POST | `/documents` | Importer et analyser un document |
| GET | `/documents` | Historique |
| GET | `/documents/{id}` | Détail d'un document |
| GET | `/documents/{id}/preview` | Aperçu PNG d'une page, avec surlignage des valeurs (`highlight`) |
| POST | `/documents/{id}/extract` | Relancer l'extraction |
| POST | `/documents/retry-failed` | Relancer les extractions en échec (appelé par n8n) |
| POST | `/chat` | Poser une question à l'assistant |
| GET | `/chat/status` | Documents indexés pour l'assistant |
| POST | `/chat/reindex` | Indexer les documents existants |
| GET | `/documents/learning/{categorie}` | Ce que l'IA a appris des corrections |
| PATCH | `/documents/{id}/fields` | Corriger et valider les champs |
| GET | `/documents/{id}/corrections` | Historique des corrections |
| GET | `/documents/{id}/export` | Export CSV / JSON d'un document |
| GET | `/documents/export?category=` | Export d'une catégorie |
| GET | `/stats` | Indicateurs du tableau de bord |

## Workflows n8n

Deux workflows, à importer dans n8n depuis le dossier `n8n/` :

| Workflow | Déclenchement | Rôle |
|---|---|---|
| `depot_document.json` | Formulaire de dépôt | Envoie le fichier à l'API, puis affiche « Document accepté » ou « Document à vérifier » avec les raisons (confiance faible, contrôle en échec, extraction ratée) |
| `relance_extractions.json` | Toutes les heures | Appelle `POST /documents/retry-failed` pour récupérer les documents dont l'extraction a échoué (Gemini indisponible), puis produit un bilan |

Le premier montre une interaction avec l'utilisateur, le second une tâche planifiée sans intervention humaine.

Les deux nœuds HTTP s'authentifient avec un identifiant n8n de type **Header Auth** nommé « DocuMind API (X-API-Key) » : nom `X-API-Key`, valeur = la clé générée dans l'onglet **Administration** pour un compte de rôle « Service (n8n) ».

## Tests

```powershell
cd backend
python -m pytest
```

107 tests : catalogue, contrôles métier, classification, extraction, assistant RAG, API de bout en bout, authentification, rôles et isolation des documents entre utilisateurs. Ils tournent sur une base PostgreSQL séparée (`documind_test`) et **n'appellent jamais Gemini** (réponses simulées). GitHub Actions les lance à chaque push sur `main` et sur chaque Pull Request.

## Structure du projet

```text
documind-ai/
├── backend/
│   ├── app/
│   │   ├── api/            routes : authentification, documents, catégories, statistiques, assistant
│   │   ├── models/         tables : documents, corrections, utilisateurs, clés d'API, journal d'audit
│   │   ├── security.py     jetons, mots de passe, rôles, isolation des documents
│   │   ├── services/       OCR, classification, extraction, assistant RAG, appel à Gemini
│   │   ├── categories.py   catalogue des 32 catégories
│   │   ├── db.py
│   │   └── main.py
│   └── tests/              tests pytest
├── frontend/               interface Streamlit (app, tableau de bord, thème)
├── evaluation/             scripts et résultats des évaluations
├── data/ground_truth/      vérités terrain du jeu de test
├── n8n/                    workflow exporté
├── .github/workflows/      intégration continue
├── docker-compose.yml      PostgreSQL + n8n
└── INSTALLATION.md
```

## Authentification et rôles

- **Connexion** : identifiant + mot de passe ; l'API renvoie un **jeton JWT** signé (PyJWT, HS256), valable 2 heures (`ACCESS_TOKEN_MINUTES`). Le secret de signature est `JWT_SECRET` dans `.env`.
- **Mots de passe** : jamais stockés, seulement leur empreinte **Argon2id** (pwdlib). 8 caractères minimum, lettres et chiffres.
- **Anti-force brute** : après 5 échecs consécutifs, le compte est bloqué 15 minutes. Le message d'erreur est le même que le compte existe ou non.
- **Révocation immédiate** : changer son mot de passe, changer de rôle ou désactiver un compte invalide tous ses jetons.
- **n8n** : compte de rôle « service » avec une **clé d'API** (en-tête `X-API-Key`) ; seule l'empreinte SHA-256 de la clé est stockée.
- **Journal d'audit** : connexions (réussies, échouées, bloquées), imports, corrections, validations, suppressions, gestion des comptes.

| Rôle | Documents visibles | Importer, corriger, valider, supprimer | Gérer les comptes |
|---|---|---|---|
| Administrateur | Tous | Oui | Oui |
| Utilisateur | Les siens | Oui (les siens) | Non |
| Lecteur | Tous | Non (lecture seule) | Non |
| Service (n8n) | Les siens | Importer et relancer les extractions | Non |

**Isolation des documents** : chaque document a un propriétaire. Un utilisateur ne peut ni voir, ni exporter, ni modifier les documents d'un autre (réponse 404 : l'API ne révèle même pas qu'ils existent). L'isolation s'applique aussi à l'**assistant** (calculs SQL et recherche dans les extraits), au **tableau de bord** et à la **détection des doublons**. Des tests le vérifient, par exemple : « le chatbot de A ne lit jamais les extraits de B ».

## Confidentialité

- La clé Gemini reste dans `.env`, jamais versionné.
- Seuls des documents **fictifs ou anonymisés** sont envoyés à l'IA.
- **Minimisation des données sensibles** : seuls les 4 derniers chiffres d'un compte bancaire et les 3 derniers caractères d'une pièce d'identité sont extraits ; aucun diagnostic médical n'est extrait.

## Assistant v2 : routage des questions

L'assistant analyse d'abord chaque question avec Gemini (sortie JSON imposée) et choisit la bonne stratégie :

| Type de question | Exemple | Stratégie |
|---|---|---|
| Liste | « Quels documents concernent EMSI Marrakech ? » | requête SQL sur toute la base (texte, nom de fichier, champs extraits) |
| Comptage | « Combien de devis avons-nous ? » | requête SQL, nombre exact |
| Somme | « Quel est le total TTC des factures ? » | requête SQL sur le champ numérique, total + détail par document |
| Question précise | « Quel est le montant TTC du devis de Sahara Informatique ? » | RAG hybride : vecteurs pgvector + recherche plein texte PostgreSQL (`to_tsvector('french')`), fusion par Reciprocal Rank Fusion, puis réponse rédigée par Gemini avec les sources |

- **Réponses calculées** : listes, comptages et sommes ne passent pas par l'IA générative, donc aucun risque d'invention et aucun document oublié.
- **Recherche hybride** : les vecteurs trouvent le sens, la recherche plein texte trouve les noms propres et références exactes (« Zanzibar », « DV-2026-418 »).
- **Mémoire de conversation** : les 6 derniers messages sont envoyés avec la question ; « Et son montant HT ? » est compris comme la suite de la question précédente.
- L'interface indique pour chaque réponse si elle est *calculée sur toute la base* ou *rédigée par l'IA à partir des extraits cités*.

## Doublons et reclassement

- **Détection des doublons** : chaque fichier importé reçoit une empreinte SHA-256. Un fichier déjà connu n'est pas ré-analysé : l'analyse de l'original est réutilisée (aucun appel à l'IA, réponse instantanée) et le document est marqué « Doublon de #N ».
- Les doublons sont **ignorés par l'assistant** (listes, comptages, sommes) et ne sont pas indexés.
- Au démarrage, l'API repère les doublons déjà présents dans la base ; l'onglet Historique permet de les supprimer en un clic (si un original est supprimé, son premier doublon prend sa place).
- **Reclassement** : les documents « Autre » importés avant l'ajout des 32 catégories peuvent être reclassés par l'IA (`POST /documents/reclassify-others`, ou `POST /documents/{id}/reclassify`).

## Limites et perspectives

- Jeu de test fictif : à compléter par de vrais documents anonymisés.
- OCR fragile sur les photos de mauvaise qualité (flou, angle, éclairage).
- Dépendance au service Gemini (quotas, surcharges), atténuée par les modèles de secours et les mots-clés.
- Seuls les fichiers strictement identiques sont reconnus comme doublons : une nouvelle photo ou un nouveau scan du même document est analysé comme un nouveau document.
- Pistes : rapport hebdomadaire n8n, déploiement Docker complet.

## Équipe

- Wiam Talbi Alami Idrissi — [@wiamtalbi2002-coder](https://github.com/wiamtalbi2002-coder)
- Salma Elfataoui — [@salivx](https://github.com/salivx)
- Mohammed Manour — [@manourmohammed](https://github.com/manourmohammed)
- Youssef Ould Bouya — [@Youssef-olb10](https://github.com/Youssef-olb10)
- Othmane El Kiassi — [@Othmaneelkiassi](https://github.com/Othmaneelkiassi)
- Kenza Galmani — [@Kenzagl](https://github.com/Kenzagl)