# Audiobook Bot

Bot Discord qui cherche des audiobooks sur AudioBookBay via [ABBA](https://github.com/ekwoodrich/audiobookbay-automated-api), télécharge via qBittorrent, et les rend disponibles dans Audiobookshelf (accessible depuis AudioBooth sur iPhone).

## Architecture

```
Discord (/search)
    ↓
audiobook-bot (Python)
    ↓ GET /api/search + POST /api/download
audiobook-backend / ABBA (Flask)
    ↓ magnet link
audiobook-qbittorrent
    ↓
/volume1/Hiba/audiobooks (NAS)
    ↓
audiobookshelf → AudioBooth (iPhone)
```

## Structure du projet

```
.
├── bot.py               # Point d'entrée — bot Discord, commandes slash, boucle de progression
├── abba_client.py       # Client HTTP vers ABBA (/api/search, /api/download)
├── qbit_client.py       # Client HTTP vers qBittorrent (login, suivi torrent, suppression)
├── docker_utils.py      # Recrée le container audiobook-backend avec un nouveau ABB_HOSTNAME
├── config.py            # Charge les variables d'environnement (.env)
├── storage.py           # Persiste les stats de téléchargement dans data/settings.json
├── Dockerfile           # Image Python pour audiobook-bot
├── docker-compose.yml   # Orchestration des 4 containers
├── requirements.txt     # Dépendances Python
└── .env.example         # Template de configuration
```

### Rôle de chaque fichier

**`bot.py`**
Cœur du bot. Définit les 3 commandes Discord (`/search`, `/delete`, `/domaine`), la vue dropdown `SearchView`, et `_execute_download` qui orchestre le flow complet : envoi à ABBA → attente torrent dans qBittorrent → boucle de progression → nettoyage.

**`abba_client.py`**
Deux fonctions : `search(titre)` appelle `GET /api/search` sur ABBA et retourne la liste des résultats. `download(link, title)` appelle `POST /api/download` pour déclencher le téléchargement.

**`qbit_client.py`**
Gère tout ce qui touche à qBittorrent : login avec session cookie, `find_recent_torrent` pour récupérer le hash du torrent ajouté par ABBA, `get_torrent_info` pour suivre la progression, `delete_torrent` pour nettoyer après téléchargement.

**`docker_utils.py`**
Utilisé par `/domaine`. Arrête le container `audiobook-backend`, le recrée via l'API Docker avec la nouvelle valeur de `ABB_HOSTNAME`, et le redémarre. Nécessite que le socket Docker soit monté dans le container bot.

**`config.py`**
Charge le `.env` via `python-dotenv` et expose les constantes utilisées dans tous les autres modules.

**`storage.py`**
Sauvegarde le nombre total de téléchargements et le dernier livre téléchargé dans `data/settings.json`. Appelé après chaque download réussi.

---

## Commandes Discord

| Commande | Description |
|---|---|
| `/search <titre>` | Cherche sur AudioBookBay, affiche un menu pour choisir et télécharger |
| `/delete` | Liste les torrents en cours et permet d'en supprimer un |
| `/domaine <domaine>` | Change le domaine AudioBookBay utilisé par ABBA (ex: `audiobookbay.lu`) |

## Déploiement sur NAS Synology

### 1. Préparer les dossiers

```bash
mkdir -p /volume2/Server/audiobooks/qbit-config
mkdir -p /volume2/Server/audiobooks/data
mkdir -p /volume2/Server/audiobooks/audiobookshelf-config
mkdir -p /volume2/Server/audiobooks/audiobookshelf-metadata
mkdir -p /volume1/Hiba/audiobooks
chmod 777 /volume1/Hiba/audiobooks
```

### 2. Configurer le `.env`

```bash
cp .env.example .env
nano .env
```

Remplir :
- `DISCORD_TOKEN` — token du bot Discord
- `DISCORD_GUILD_ID` — ID du serveur Discord (clic droit sur le serveur → Copier l'identifiant)
- `ABB_HOSTNAME` — domaine AudioBookBay actuel (ex: `audiobookbay.lu`)
- `QBIT_PASSWORD` — mot de passe qBittorrent (à définir après premier lancement)

### 3. Créer le bot Discord

1. [discord.com/developers](https://discord.com/developers/applications) → New Application → Bot → copier le token
2. Activer **Message Content Intent** dans l'onglet Bot
3. OAuth2 → URL Generator → scopes `bot` + `applications.commands` → inviter sur ton serveur
4. Récupérer le **Guild ID** : clic droit sur le serveur → Copier l'identifiant

### 4. Lancer les containers

```bash
cd /volume2/Server/audiobooks
sudo docker compose up -d --build
```

### 5. Configurer qBittorrent

Ouvre `http://<IP-NAS>:8085` → Outils → Options → Interface Web → Authentification → changer le mot de passe.

Mettre à jour `QBIT_PASSWORD` dans `.env`, puis :

```bash
sudo docker compose up -d audiobook-bot
```

### 6. Configurer Audiobookshelf

Ouvre Audiobookshelf → Settings → Libraries → Add Library :
- **Name** : Audiobooks
- **Type** : Book
- **Folder** : `/audiobooks`

Settings → Metadata Providers → activer **Audible** en priorité.

---

## Problèmes rencontrés et solutions

### ABB : certificat SSL expiré

**Symptôme** : `ABBA search error: SSL certificate verify failed`

**Cause** : Le domaine `audiobookbay.is` a son certificat expiré.

**Solution** : Utiliser la commande `/domaine audiobookbay.lu` dans Discord, ou changer `ABB_HOSTNAME` dans `.env` et relancer `audiobook-backend`.

---

### qBittorrent inaccessible depuis l'extérieur

**Symptôme** : `http://mondomaine.fr:8085` ne répond pas depuis l'extérieur.

**Cause** : qBittorrent bloque les requêtes dont le Host header ne correspond pas à `localhost`.

**Solution** : Ajouter ces lignes dans `qbit-config/qBittorrent/qBittorrent.conf` :

```
WebUI\CSRFProtection=false
WebUI\HostHeaderValidation=false
```

Puis redémarrer le container : `sudo docker compose restart audiobook-qbittorrent`

---

### qBittorrent : erreur 401 Unauthorized

**Symptôme** : Le bot retourne `HTTP 401 'Unauthorized'` en essayant de se connecter à qBittorrent.

**Causes possibles** :
1. `QBIT_PASSWORD` dans `.env` ne correspond pas au mot de passe dans l'UI qBittorrent
2. Le container a été redémarré sans recréation (`restart` ne recharge pas le `.env`)

**Solution** :
```bash
# Vérifier le mot de passe que le bot utilise réellement
sudo docker exec audiobook-bot python3 -c "import config; print(config.QBIT_PASSWORD)"

# Recréer le container pour recharger le .env
sudo docker compose up -d audiobook-bot
```

> ⚠️ `docker compose restart` ne recharge PAS le `.env`. Toujours utiliser `docker compose up -d` après modification du `.env`.

---

### qBittorrent : tous les torrents en erreur (0 seeds)

**Symptôme** : Les torrents s'ajoutent mais restent en état `error` avec 0 seeders.

**Cause** : Le dossier de destination n'est pas accessible en écriture par qBittorrent (qui tourne en UID 1000).

**Solution** :
```bash
chmod 777 /volume1/Hiba/audiobooks
```

---

### Conflits de ports sur le NAS

**Symptôme** : `docker compose up` échoue avec `port already in use`.

**Ports par défaut pris sur ce NAS** :
- `8080` → pris par un autre service → utiliser `8085:8080`
- `6881` → pris par film_agent → utiliser `6882:6881`

Modifier dans `docker-compose.yml` si nécessaire.

---

### Freebox : port forwarding

Pour accéder à qBittorrent depuis l'extérieur, configurer dans la Freebox (Paramètres → Réseau avancé → Redirections de ports) :

| Protocole | Port WAN | Port LAN | Destination |
|---|---|---|---|
| TCP | 8085 | 8085 | IP du NAS |
| TCP | 6882 | 6882 | IP du NAS |
| UDP | 6882 | 6882 | IP du NAS |

---

### DSM Firewall

Si le pare-feu Synology est actif (DSM → Panneau de configuration → Sécurité → Pare-feu), ajouter des règles pour autoriser les ports 8085 et 6882.

---

### qBittorrent : permissions du dossier de config

**Symptôme** : qBittorrent ne démarre pas ou perd sa config.

**Solution** :
```bash
chown -R Hiba:users /volume2/Server/audiobooks/qbit-config
chmod 777 /volume2/Server/audiobooks/qbit-config
```

---

### Container fantôme dans le Container Manager DSM

**Symptôme** : Un container apparaît dans l'UI Synology mais `docker rm` dit "No such container".

**Solution** : Redémarrer le service Docker via DSM → Gestionnaire de paquets → Docker → Arrêter/Démarrer. Les containers avec `restart: unless-stopped` redémarrent automatiquement.

---

### ABBA_URL avec triple slash

**Symptôme** : `Invalid URL 'http:///audiobook-backend:5078': No host supplied`

**Cause** : Typo dans `.env` — `ABBA_URL` contient `http:///` au lieu de `http://`.

**Solution** : Corriger dans `.env` :
```
ABBA_URL=http://audiobook-backend:5078
```

---

### ABB_HOSTNAME manquant dans `.env`

**Symptôme** : ABBA utilise `audiobookbay.is` (domaine par défaut) malgré la config.

**Cause** : `ABB_HOSTNAME` absent du `.env` → docker-compose utilise l'ancienne valeur par défaut codée en dur.

**Solution** : Ajouter dans `.env` :
```
ABB_HOSTNAME=audiobookbay.lu
```
Puis recréer le container : `sudo docker compose up -d audiobook-backend`

---

## Commandes utiles

```bash
# Logs en temps réel
sudo docker logs audiobook-bot -f
sudo docker logs audiobook-backend -f
sudo docker logs audiobook-qbittorrent -f

# Rebuild sans cache
sudo docker compose build --no-cache audiobook-bot
sudo docker compose up -d audiobook-bot

# Rebuild tout
sudo docker compose build --no-cache && sudo docker compose up -d

# Vérifier les containers actifs
sudo docker ps

# Vérifier les variables d'environnement du bot
sudo docker exec audiobook-bot python3 -c "import config; print(config.QBIT_URL, config.QBIT_PASSWORD, config.ABBA_URL)"
```
