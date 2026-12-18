# Installer DocuMind AI sur son PC (Windows)

Guide pour les membres du groupe. Comptez environ 30 minutes la première fois.
Toutes les commandes se lancent dans **PowerShell** (le terminal de VS Code convient).

## 1. Logiciels à installer une seule fois

| Logiciel | Lien | Remarque |
|---|---|---|
| Git | https://git-scm.com/download/win | Options par défaut |
| Python 3.10 | https://www.python.org/downloads/release/python-3108/ | Cocher « Add Python to PATH » |
| Docker Desktop | https://www.docker.com/products/docker-desktop/ | Le lancer avant de travailler |
| Tesseract OCR | https://github.com/UB-Mannheim/tesseract/wiki | Cocher les langues **French** et **English** |
| VS Code | https://code.visualstudio.com/ | Éditeur conseillé |

## 2. Accepter l'invitation GitHub

Ouvrez https://github.com/notifications et acceptez l'invitation au dépôt `documind-ai`.

## 3. Récupérer le projet

```powershell
mkdir C:\projets
cd C:\projets
git clone https://github.com/wiamtalbi2002-coder/documind-ai.git
cd C:\projets\documind-ai
```

## 4. Environnement Python

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
pip install streamlit requests pandas altair reportlab
```

Si PowerShell refuse d'activer l'environnement : `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, puis recommencez.

## 5. Fichier de configuration `.env`

```powershell
Copy-Item .env.example .env
code .env
```

Dans `.env`, remplacez :
- `GEMINI_API_KEY` par **votre propre clé**, créée gratuitement sur https://aistudio.google.com/apikey
- `TESSERACT_CMD` par le chemin de Tesseract s'il est différent de `C:\Program Files\Tesseract-OCR\tesseract.exe`
- `JWT_SECRET` par un secret aléatoire (il signe les jetons de connexion). Pour le générer :
  `python -c "import secrets; print(secrets.token_urlsafe(48))"`

Au premier lancement de l'interface, créez le **compte administrateur** ; les autres comptes se créent ensuite dans l'onglet **Administration**.

Règles de sécurité :
- ne **jamais** publier sa clé (pas de commit du `.env`, pas de capture d'écran) ;
- n'envoyer à Gemini que des documents **fictifs ou anonymisés**.

## 6. Base de données et n8n (Docker)

Docker Desktop doit être lancé.

```powershell
docker compose up -d
docker ps
```

Vous devez voir `documind-postgres` et `documind-n8n`. Si le port 5434 est déjà pris sur votre PC, changez `POSTGRES_PORT` dans `.env`, puis relancez `docker compose up -d`.

## 7. Lancer l'application

Terminal 1, l'API :

```powershell
cd C:\projets\documind-ai\backend
..\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --host 0.0.0.0
```

Vérification : http://localhost:8000/health doit afficher `{"status":"ok"}`.

Terminal 2, l'interface :

```powershell
cd C:\projets\documind-ai
.\.venv\Scripts\Activate.ps1
streamlit run frontend\app.py
```

Ouvrez http://localhost:8501 : la barre de gauche doit indiquer **API connectée**.

## 8. Données de test

Les documents de test (`data/samples`) ne sont pas sur GitHub. Demandez le dossier à l'équipe et copiez-le dans `C:\projets\documind-ai\data\samples`. Les vérités terrain (`data/ground_truth`) sont déjà dans le dépôt.

## 9. Travailler en équipe avec Git

Ne jamais travailler directement sur `main`.

```powershell
git checkout main
git pull
git checkout -b feature/nom-de-ma-tache
# ... modifications ...
git add -A
git commit -m "Description claire du changement"
git push -u origin feature/nom-de-ma-tache
```

Ouvrez ensuite la Pull Request sur GitHub et demandez une relecture avant de fusionner.

## Problèmes fréquents

| Symptôme | Solution |
|---|---|
| `No module named app` | Lancer uvicorn depuis le dossier `backend` |
| `password authentication failed` | Vérifier `POSTGRES_PORT` dans `.env` (un PostgreSQL local occupe peut-être 5432) |
| L'interface affiche « API indisponible » | Vérifier que le terminal d'uvicorn tourne toujours |
| `429 RESOURCE_EXHAUSTED` | Quota gratuit de Gemini atteint : réessayer plus tard |
| `503 UNAVAILABLE` | Gemini est surchargé : l'application bascule sur les mots-clés |