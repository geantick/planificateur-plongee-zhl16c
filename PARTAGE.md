# Partager le planificateur — Android, Windows, fichier unique

Quatre façons d'utiliser ou d'envoyer le planificateur (le moteur ZH-L16C est identique partout).

| Fichier | Pour qui | Installation |
|---|---|---|
| `PlanificateurPlongee.apk` (4,8 Mo) | Téléphone Android ≥ 8 | Envoi direct, aucune installation de navigateur requise |
| `PlanificateurPlongee.exe` (110 Mo) | Windows | Double-clic, aucune installation |
| `planificateur-plongee-a-partager.html` (80 Ko) | Tout le monde (PC, Android, tablette) | Double-clic / ouvrir dans un navigateur |
| `planificateur-web.zip` | Hébergement web (PWA installable) | Dézipper sur un hébergeur HTTPS |

Les fichiers livrés sont dans **`dist-plongee/`** (à la racine du dossier parent de `planificateur-plongee/`).

## 1. Android — application installable (PWA)

1. Hébergez le contenu de `planificateur-web.zip` en **HTTPS** sur un hébergement statique
   (ex. GitHub Pages : nouveau dépôt → déposez les fichiers → *Settings → Pages → déployer depuis une branche* ;
   ou Netlify Drop / Vercel en glisser-déposer du dossier dézippé).
2. Sur le téléphone, ouvrez l'URL dans **Chrome**, puis touchez **« Installer l'application »**
   (bouton proposé dans la page, ou menu **⋮ → Installer l'application**).
3. L'app apparaît sur l'écran d'accueil avec son icône, s'ouvre en plein écran et **fonctionne hors-ligne**
   après la première visite (service worker).

> En ouverture locale (`file://`), l'installation PWA et le hors-ligne ne sont pas proposés par Chrome — c'est normal, utilisez l'APK ou le fichier HTML unique ci-dessous.

## 2. Android — APK direct (sans hébergement)

1. Envoyez `PlanificateurPlongee.apk` (message, mail, USB, Bluetooth…).
2. Sur le téléphone, ouvrez le fichier puis autorisez l'installation depuis l'application émettrice
   (« Sources inconnues » ponctuel) → **Installer**.
3. L'app « Plongée ZH-L16C » apparaît dans le lanceur. Android 8.0+ (API 26) minimum, aucun réseau requis.

Notes : APK **debug** signé avec la clé de debug Android — parfait pour un usage personnel ou familial.
Pour le Play Store, il faudrait une signature release (keystore) et un build AAB
(`gradlew bundleRelease`) dans le projet `planificateur-android/`.

## 3. Windows — exécutable portable

Double-cliquez `PlanificateurPlongee.exe` : rien à installer, la fenêtre du planificateur s'ouvre.
L'exécutable n'étant pas signé numériquement, Windows SmartScreen peut avertir
(« Éditeur inconnu ») : **Plus d'infos → Exécuter quand même**.

## 4. Fichier HTML unique (le plus simple pour envoyer à une personne)

`planificateur-plongee-a-partager.html` contient tout (interface + moteur) en un seul fichier de ~80 Ko :
double-clic sur PC Windows/macOS/Linux, ou l'ouvrir avec le navigateur sur Android.
Aucun serveur, aucun compte. (Pas d'installation d'icône d'écran d'accueil dans ce mode : pour cela, préférez la PWA §1 ou l'APK §2.)

## 5. Mettre à jour / reconstruire

```powershell
# Web (+ icônes PWA et fichier unique)
cd planificateur-plongee
python build_icons.py      # régénère icons/*.png
python build_single.py     # régénère planificateur-plongee-a-partager.html

# Android (APK debug) — nécessite le JDK Android Studio et le SDK Android
cd ..\planificateur-android
# recopier les fichiers web dans www\ (index.html, planner.js, manifest.webmanifest, sw.js, icons\)
$env:JAVA_HOME="C:\Program Files\Android\Android Studio\jbr"; $env:ANDROID_HOME="$env:LOCALAPPDATA\Android\Sdk"
npx cap sync android
cd android; .\gradlew.bat assembleDebug
# APK produit : android\app\build\outputs\apk\debug\app-debug.apk

# Windows (exe portable)
cd ..\planificateur-desktop
# recopier les fichiers web dans ce dossier, puis :
npm run dist
# Exe produit : dist\PlanificateurPlongee.exe
```

## Avertissement

Outil de planification uniquement : ne remplace ni un ordinateur de plongée validé, ni une formation,
ni l'avis d'un moniteur ou d'un médecin. Les mélanges à l'hélium sont hors domaine MADECO.
