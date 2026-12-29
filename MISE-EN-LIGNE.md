# Mettre le planificateur sur GitHub + GitHub Pages

Le site (PWA) est à la racine de ce dossier : `index.html`, `planner.js`,
`manifest.webmanifest`, `sw.js`, `icons/`. Le code Python et les tests sont
dans `src/`. L'APK et l'exe ne vont **pas** dans le dépôt : ils se publient
en *Release* (limite GitHub de 100 Mo par fichier versionné ; l'exe fait ~105 Mo).

## Voie simple (sans Git, via le navigateur)

1. Créez un compte sur https://github.com (si besoin), puis
   **New repository** : nom `planificateur-plongee`, visibilité **Public**, cochez « Add a README » *non* (le README est déjà dans le kit).
2. Sur la page du dépôt vide : **uploading an existing file**, glissez-y tout le contenu dézippé du kit
   (les fichiers à la racine + dossiers `icons/` et `src/`), puis **Commit changes**.
3. Dans le dépôt : **Settings → Pages** → *Source: Deploy from a branch*, branche `main`, dossier `/ (root)` → **Save**.
4. Attendez 1–2 min : le site est en ligne sur
   `https://<votre-nom>.github.io/planificateur-plongee/`.

## Installation sur Android ensuite

Ouvrez cette URL dans **Chrome** sur le téléphone → **Installer l'application**
(ou menu ⋮ → Installer). L'icône apparaît sur l'écran d'accueil et l'app fonctionne hors-ligne.

## Publier l'APK et l'exe en Release

Dans le dépôt : **Releases → Draft a new release** → tag `v1.1`, puis joignez
`PlanificateurPlongee.apk` et `PlanificateurPlongee.exe` (dossier `dist-plongee/`).
Les liens de téléchargement de la release sont ceux à partager.

## Voie Git (optionnel)

```powershell
cd github-planificateur
git init
git add .
git commit -m "Planificateur de plongée ZH-L16C v1.1"
git branch -M main
git remote add origin https://github.com/<votre-nom>/planificateur-plongee.git
git push -u origin main
```

(Identifiants demandés par le navigateur lors du premier push.)
