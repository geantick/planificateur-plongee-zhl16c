"""Construit un fichier HTML autonome (JS inline) à partager tel quel.

Usage : python build_single.py
Sortie : planificateur-plongee-a-partager.html (à envoyer par message/mail/USB ;
double-clic sur Windows, ouverture dans le navigateur sur Android).
"""
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    html = open(os.path.join(HERE, "index.html"), encoding="utf-8").read()
    js = open(os.path.join(HERE, "planner.js"), encoding="utf-8").read()
    # Retirer les dépendances externes (manifeste, icônes, service worker)
    html = re.sub(r'<link rel="manifest"[^>]*>\n?', "", html)
    html = re.sub(r'<link rel="icon"[^>]*>\n?', "", html)
    html = re.sub(r'<link rel="apple-touch-icon"[^>]*>\n?', "", html)
    html = re.sub(r"\n\s*if \('serviceWorker'.*?\n\s*\}\n", "\n", html, flags=re.S)
    html = html.replace('<script src="planner.js"></script>', "<script>\n" + js + "\n</script>")
    out = os.path.join(HERE, "planificateur-plongee-a-partager.html")
    open(out, "w", encoding="utf-8").write(html)
    print("Généré :", out, f"({os.path.getsize(out)//1024} Ko)")


if __name__ == "__main__":
    main()
