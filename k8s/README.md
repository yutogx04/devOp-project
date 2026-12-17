# Déploiement Kubernetes et monitoring (Minikube)

Ce document décrit les dossiers `k8s/` et `monitoring/` : comment déployer, tester, surveiller et dépanner l'application MLOps sur Minikube.

## 1. Architecture

| Composant | Type de Service | Port | Accès |
|---|---|---|---|
| gui (nginx) | NodePort | 80 -> 30081 | `http://<minikube-ip>:30081` |
| prediction-api | NodePort | 8000 -> 30080 | `http://<minikube-ip>:30080` |
| auth-service | ClusterIP | 8002 | via nginx (`/auth/`) |
| inference-service | ClusterIP | 8001 | interne (appelé par prediction-api) |
| postgres | ClusterIP | 5432 | interne, volume persistant 1 Gi |
| Grafana | NodePort | 30300 | `http://<minikube-ip>:30300` |
| Prometheus | NodePort | 30900 | `http://<minikube-ip>:30900` |

Adresse de Minikube : `minikube ip` (généralement `192.168.49.2`).

## 2. Contenu de `k8s/`

| Fichier | Rôle |
|---|---|
| `00-configmap.yaml` | ConfigMap `mlops-config` (variables non sensibles) et `postgres-init` (script SQL d'initialisation) |
| `02-postgres.yaml` | PVC, Deployment (stratégie `Recreate`) et Service de Postgres |
| `03-inference-service.yaml` | Service de modèle (`startupProbe` pour le chargement lent) |
| `04-prediction-api.yaml` | API publique, init container `wait-for-postgres`, vérification du JWT |
| `05-auth-service.yaml` | Inscription, connexion, émission des JWT |
| `06-gui.yaml` | Interface web nginx (`API_URL` et `AUTH_URL`) |
| `secret.yaml.example` | Modèle du Secret, uniquement des valeurs `CHANGE_ME` |

## 3. Secrets : règles

Le Secret `mlops-secret` contient `POSTGRES_PASSWORD`, `DATABASE_URL` et `JWT_SECRET_KEY`.

- Ne jamais committer de vrai secret. `k8s/secret.yaml` reste local (idéalement hors du dépôt, par exemple `~/secrets-local/`).
- Créer le fichier local à partir de l'exemple :
  ```bash
  cp k8s/secret.yaml.example ~/secrets-local/secret.yaml
  # remplacer les CHANGE_ME (si le mot de passe contient @, écrire %40 dans DATABASE_URL)
  kubectl apply -f ~/secrets-local/secret.yaml
  ```
- `JWT_SECRET_KEY` doit être identique pour auth-service (signature) et prediction-api (vérification). Une clé aléatoire se génère avec `openssl rand -hex 32`.
- Ne pas faire `kubectl apply -f k8s/` sur tout le dossier : un secret local pourrait écraser celui du cluster. Appliquer les fichiers un par un.
- Pour `git add`, toujours lister les fichiers explicitement (jamais `git add .`).

## 4. Démarrage

```bash
minikube start
kubectl apply -f ~/secrets-local/secret.yaml
kubectl apply -f k8s/00-configmap.yaml
kubectl apply -f k8s/02-postgres.yaml
kubectl apply -f k8s/03-inference-service.yaml
kubectl apply -f k8s/04-prediction-api.yaml
kubectl apply -f k8s/05-auth-service.yaml
kubectl apply -f k8s/06-gui.yaml
kubectl get pods -w          # attendre 5 pods 1/1 Running
```

Après un redémarrage du PC, si les pods ne sont pas prêts :

```bash
minikube start
kubectl rollout restart deploy/prediction-api deploy/auth-service
kubectl get pods -w
```

## 5. Test de bout en bout

```bash
IP=$(minikube ip)

# inscription (JSON avec email)
curl -s -X POST http://$IP:30081/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"test@example.com","password":"MotDePasseDeTest"}'

# connexion (formulaire OAuth2, username = email)
curl -s -X POST http://$IP:30081/auth/login \
  -d "username=test@example.com&password=MotDePasseDeTest"
# -> {"access_token":"...","token_type":"bearer"}

# prédiction (remplacer TOKEN)
curl -s -X POST http://$IP:30080/predict \
  -H "Authorization: Bearer TOKEN" -H "Content-Type: application/json" \
  -d '{"features":[5.1,3.5,1.4,0.2]}'

# historique de l'utilisateur
curl -s http://$IP:30080/predictions -H "Authorization: Bearer TOKEN"
```

## 6. Mise à l'échelle et reprise

```bash
kubectl scale deployment prediction-api --replicas=3
kubectl get pods -w
kubectl delete pod -l app=prediction-api --wait=false   # Kubernetes recrée les pods
kubectl scale deployment prediction-api --replicas=1
```

L'API est sans état (le JWT contient tout, les données sont en base), elle peut donc être répliquée librement. Postgres reste à 1 réplica (volume ReadWriteOnce).

## 7. Monitoring (`monitoring/`)

Installation avec Helm (kube-prometheus-stack) :

```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo update
helm upgrade --install monitoring prometheus-community/kube-prometheus-stack \
  -n monitoring --create-namespace -f monitoring/values.yaml
kubectl apply -f monitoring/alerts.yaml
```

- Grafana : `http://$(minikube ip):30300`. Le mot de passe administrateur se lit avec :
  ```bash
  kubectl get secret -n monitoring monitoring-grafana -o jsonpath='{.data.admin-password}' | base64 -d; echo
  ```
- Prometheus : `http://$(minikube ip):30900` (onglets Alerts et Targets).
- Alternative sans NodePort : `kubectl port-forward -n monitoring svc/monitoring-grafana 3000:80`.

Cinq alertes (`PrometheusRule` `mlops-alerts`) :

| Alerte | Condition | Gravité |
|---|---|---|
| PredictionApiDown | aucun réplica disponible pendant 1 min | critical |
| InferenceServiceDown | idem, pour inference-service | critical |
| PostgresDown | idem, pour postgres | critical |
| PodHighMemory | mémoire > 85 % de la limite pendant 2 min | warning |
| PodRestartingOften | plus de 2 redémarrages en 10 min | warning |

Test d'une alerte : `kubectl scale deployment prediction-api --replicas=0`, attendre environ 2 minutes (Prometheus > Alerts : Pending puis Firing), puis remettre `--replicas=1`.

Limite connue : les applications exposent `/metrics`, mais aucun `ServiceMonitor` n'existe encore, donc les métriques applicatives (latence, nombre de requêtes) ne sont pas collectées automatiquement. Les alertes reposent sur kube-state-metrics et cAdvisor. Amélioration prévue : ajouter un `ServiceMonitor`.

## 8. Dépannage

| Symptôme | Cause probable | Solution |
|---|---|---|
| `CrashLoopBackOff`, `password authentication failed` | le mot de passe du Secret ne correspond pas à celui de la base | `ALTER USER mlops PASSWORD '...'` dans Postgres, puis `rollout restart` |
| `ImagePullBackOff`, `lookup registry-1.docker.io ... server misbehaving` | DNS du nœud Minikube défaillant | écrire des DNS publics dans `/etc/resolv.conf` du nœud (`minikube ssh`), puis `rollout restart` |
| `mapping values are not allowed` au déploiement | indentation YAML incorrecte | valider avec `kubectl apply --dry-run=client -f fichier.yaml` |
| `/predict` renvoie 503 juste après un déploiement | inference-service charge encore le modèle | attendre (startupProbe jusqu'à 180 s) |
| Inscription : 422 depuis l'interface | le formulaire envoie `username` au lieu de `email` | corriger le champ côté GUI |
| `column users.email does not exist` | ancienne table `users` sans la colonne `email` | recréer la table selon `00-configmap.yaml` (si elle est vide) |
| Connexion refusée sur `<minikube-ip>:30080` après redémarrage | pods encore en démarrage | `kubectl get pods`, attendre `1/1`, sinon `rollout restart` |

Le script SQL d'initialisation ne s'exécute qu'au tout premier démarrage de Postgres, sur un volume vide.
