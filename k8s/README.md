# Kubernetes deployment (Minikube)

## 1. Start the cluster
```bash
minikube start --driver=docker
minikube addons enable metrics-server      # for `kubectl top`
```

## 2. Deploy
Images are pulled from Docker Hub (pushed by the Jenkins pipeline).
The Secret is NOT stored in Git. Create it once (choose your own password):
```bash
kubectl create secret generic mlops-secret \
  --from-literal=POSTGRES_PASSWORD='<password>' \
  --from-literal=DATABASE_URL='postgresql://mlops:<password>@postgres:5432/mlops_db' \
  --from-literal=JWT_SECRET_KEY="$(openssl rand -hex 32)"
```
If the password contains special characters (for example `@`), URL-encode it in
`DATABASE_URL` (`@` becomes `%40`).

Then:
```bash
kubectl apply -f k8s/
kubectl get pods,svc,pvc,configmap,secret
kubectl rollout status deployment/prediction-api
```

Manifests: `00-configmap.yaml` (config and `01-init.sql`), `02-postgres.yaml`,
`03-inference-service.yaml`, `04-prediction-api.yaml`, `05-auth-service.yaml`,
`06-gui.yaml`, and `secret.yaml.example` (template only).

### JWT_SECRET_KEY
`mlops-secret` contains `JWT_SECRET_KEY`. It is read by **auth-service** (which signs the
tokens) and by **prediction-api** (which verifies them), and it must be **identical** in
both. Without it, prediction-api falls back to a development default
(`dev-secret-change-me`) and rejects tokens issued by auth-service.

Add the key to an existing Secret, then restart the services that use it:
```bash
kubectl patch secret mlops-secret -p "{\"stringData\":{\"JWT_SECRET_KEY\":\"$(openssl rand -hex 32)\"}}"
kubectl rollout restart deployment/prediction-api deployment/auth-service
```

### Database initialization
The `01-init.sql` script in `postgres-init` only runs when the Postgres volume is empty
(first start). After changing the schema, either migrate the existing database by hand
(`ALTER TABLE ...`) or delete the PVC to start from scratch:
```bash
kubectl delete -f k8s/ --ignore-not-found
kubectl delete pvc postgres-pvc
kubectl apply -f k8s/
```
Deleting the PVC erases all data.

## 3. Demo checklist

**Access the app**
```bash
minikube service prediction-api --url          # e.g. http://192.168.49.2:30080
curl <url>/health
curl -X POST <url>/predict -H 'Content-Type: application/json' -d '{"features":[5.1,3.5,1.4,0.2]}'
curl <url>/predictions
# Swagger UI: <url>/docs
```

**Web interface (GUI)**
```bash
minikube service gui --url                     # e.g. http://192.168.49.2:30081
```
The GUI proxies `/api/` to prediction-api (`API_URL`) and the authentication routes to
auth-service (`AUTH_URL`). Both variables are set in `06-gui.yaml` without a trailing slash.

**Service-to-service communication** (prediction-api -> inference-service -> postgres)
```bash
kubectl logs deployment/prediction-api
kubectl logs deployment/inference-service        # shows POST /predict from the API
kubectl exec deploy/postgres -- psql -U mlops -d mlops_db -c "select id,prediction from predictions order by id desc limit 5;"
kubectl exec deploy/prediction-api -- python -c "import urllib.request;print(urllib.request.urlopen('http://inference-service:8001/model-info').read())"
```

**Scale a stateless service to 2 replicas**
```bash
kubectl scale deployment prediction-api --replicas=2
kubectl get pods -l app=prediction-api -o wide
kubectl get endpoints prediction-api
```

**Delete a pod and watch recovery**
```bash
kubectl get pods -w &                      # or in a second terminal
kubectl delete pod -l app=inference-service
# the Deployment recreates it; check the app still answers /predict
# Persistence: delete the postgres pod, then `curl <url>/predictions` -> the data is still there (PVC)
kubectl delete pod -l app=postgres
```

**Update through Jenkins**
1. Change something visible (for example `MODEL_VERSION` in `00-configmap.yaml`, or an API response).
2. `git commit && git push`, then run the Jenkins pipeline.
3. Stage "Deploy to Kubernetes" runs `kubectl set image` with the new tag, then `kubectl rollout status`.
4. `kubectl rollout history deployment/prediction-api` and `kubectl describe pod` show the new image tag.

## 4. Monitoring (mandatory part)
```bash
kubectl get pods -o wide
kubectl describe pod <pod>
kubectl logs -f deployment/prediction-api
kubectl top pods
kubectl get events --sort-by=.lastTimestamp
```

## Jenkins prerequisites
- `kubectl` and `docker` installed on the Jenkins agent.
- Credential `REGISTRY_CREDENTIALS` (Docker Hub), already used by the pipeline.
- Credential `KUBECONFIG_CREDENTIALS` (type "Secret file") = output of
  `kubectl config view --raw --minify --flatten` for the Minikube cluster.
  With Minikube the kubeconfig references certificate files; `--flatten` embeds them.
  Jenkins must be able to reach the Minikube API server IP.
