# Deployment & Monitoring (Kubernetes, Jenkins, Prometheus/Grafana)

This document covers sections **3.6 Kubernetes Deployment** and **3.7 Monitoring and Observability**
of the project: how the application is deployed on a local Minikube cluster, how Jenkins updates it,
and how it is monitored.

## 1. Architecture on Kubernetes

```
                 NodePort 30080
  user ──────────────► prediction-api (Deployment, 1-2 replicas)
                          │  HTTP  http://inference-service:8001
                          ▼
                       inference-service (Deployment, 1 replica, ML model)
                          
  prediction-api ──► postgres:5432 (Deployment + PersistentVolumeClaim 1Gi)
```

| Resource | Kind | Purpose |
|---|---|---|
| `prediction-api` | Deployment + Service `NodePort` (30080) | Public REST API, stateless, scalable |
| `inference-service` | Deployment + Service `ClusterIP` (8001) | Serves the ML model, internal only |
| `postgres` | Deployment + Service `ClusterIP` (5432) | Stores predictions |
| `postgres-pvc` | PersistentVolumeClaim (1Gi) | Database data survives pod restarts |
| `mlops-config` | ConfigMap | Non-sensitive settings (DB name, user, `INFERENCE_URL`, model version) |
| `postgres-init` | ConfigMap | SQL schema run at first start (`dbinit.sql`) |
| `mlops-secret` | Secret (created from the command line, not stored in Git) | `POSTGRES_PASSWORD`, `DATABASE_URL` |

All containers have `readinessProbe` and `livenessProbe` on `/health`, CPU/memory requests and limits.
`inference-service` also has a `startupProbe` (the model takes ~30 s to load).
`prediction-api` waits for PostgreSQL with an init container.

Manifests: [`k8s/`](../k8s/)

## 2. Deploy

```bash
minikube start --driver=docker --cpus=2 --memory=4096
minikube addons enable metrics-server

kubectl create secret generic mlops-secret \
  --from-literal=POSTGRES_PASSWORD='<password>' \
  --from-literal=DATABASE_URL='postgresql://mlops:<password>@postgres:5432/mlops_db'

kubectl apply -f k8s/
kubectl get pods,svc,pvc
```

![Pods](screenshots/04_get_pods.png)
![Services, PVC, ConfigMaps, Secret](screenshots/05_get_svc_pvc_cm_secret.png)

## 3. Demonstrations (3.6)

### 3.1 Accessing and using the application

```bash
URL=$(minikube service prediction-api --url)
curl $URL/health
curl -X POST $URL/predict -H 'Content-Type: application/json' -d '{"features":[5.1,3.5,1.4,0.2]}'
curl $URL/predictions
```
Swagger UI: `$URL/docs`

![Service URL](screenshots/06_service_url.png)
![GET /health](screenshots/07_health.png)
![POST /predict](screenshots/08_predict.png)
![GET /predictions](screenshots/09_predictions.png)
![Swagger UI](screenshots/49_swagger.png)

### 3.2 Communication between services

A call to `prediction-api /predict` calls `inference-service /predict` through the Kubernetes Service
DNS name `inference-service`, then stores the result in PostgreSQL through the Service `postgres`.

```bash
kubectl logs deployment/inference-service --tail=5
kubectl exec deploy/postgres -- psql -U mlops -d mlops_db \
  -c "select id,prediction,latency_ms from predictions order by id desc limit 5;"
```

![API calls inference-service](screenshots/13_api_to_inference.png)
![inference-service logs](screenshots/10_logs_inference.png)
![Rows in PostgreSQL](screenshots/12_postgres_query.png)

### 3.3 Scaling a stateless service to two replicas

```bash
kubectl scale deployment prediction-api --replicas=2
kubectl get pods -l app=prediction-api -o wide
kubectl get endpoints prediction-api
kubectl logs -l app=prediction-api --prefix --tail=5
```
Both pods are registered behind the Service (two endpoints) and both answer `POST /predict`.

![Scale to 2](screenshots/14_scale_2_replicas.png)
![Two pods Running](screenshots/15_pods_replicas.png)
![Two endpoints](screenshots/16_endpoints.png)
![Requests on both pods](screenshots/17_load_balancing.png)
![Logs of both replicas](screenshots/18_logs_both_replicas.png)

### 3.4 Deleting a pod and observing recovery

```bash
kubectl get pods -w                       # terminal 1
kubectl delete pod -l app=inference-service   # terminal 2
kubectl get events --sort-by=.lastTimestamp | tail -8
```
The Deployment immediately creates a replacement pod (`SuccessfulCreate`, `Pulled`, `Started`).
During the restart the API returns `503 Inference service unavailable`, then works again.
Deleting the `postgres` pod keeps all previous predictions thanks to the PVC.

![Before delete](screenshots/19_before_delete_inference.png)
![Delete inference pod](screenshots/20_delete_inference_pod.png)
![New pod Running](screenshots/21_inference_recovered.png)
![Predict works again](screenshots/22_predict_after_recovery.png)
![Recovery events](screenshots/26_get_events_recovery.png)
![Delete postgres pod](screenshots/23_delete_postgres_pod.png)
![Postgres recovered](screenshots/24_postgres_recovered.png)
![Data kept after postgres restart](screenshots/25_data_persisted_pvc.png)

### 3.5 Updating the application through Jenkins

The Jenkins pipeline (`Jenkinsfile`) runs: **Checkout → Build → Test → Build Docker Images → Tag Images
→ Push Images → Deploy**.

- Images are tagged `<build number>-<short commit>` (for example `6-de119ad`), plus `latest`.
- **Deploy** renders the manifests with that tag and runs `kubectl apply`, then
  `kubectl rollout status` for both services. Jenkins reaches the cluster through the
  `KUBECONFIG_CREDENTIALS` secret file credential.
- If a test fails, the following stages are skipped: nothing is pushed or deployed.

```bash
kubectl get deployment prediction-api -o jsonpath='{.spec.template.spec.containers[0].image}'
kubectl rollout history deployment/prediction-api
```

![Successful pipeline](screenshots/08-jenkins-success.png)
![Failed test, no deployment](screenshots/09-jenkins-test-failed.png)
![Deployed image tag and rollout history](screenshots/48_rollout_image_tag.png)

## 4. Monitoring (3.7)

### 4.1 Basic monitoring: logs and Kubernetes status

```bash
kubectl get pods -o wide
kubectl describe pod -l app=prediction-api
kubectl logs -f deployment/prediction-api
kubectl top pods
kubectl top nodes
kubectl get events --sort-by=.lastTimestamp
```

![kubectl top pods](screenshots/31_top_pods.png)
![kubectl top nodes](screenshots/32_top_nodes.png)
![Events](screenshots/33_get_events.png)

### 4.2 Optional extension: Prometheus and Grafana

Installed with the `kube-prometheus-stack` Helm chart (Prometheus, Alertmanager, Grafana,
kube-state-metrics, node-exporter). Settings: [`monitoring/values.yaml`](../monitoring/values.yaml).

```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm install monitoring prometheus-community/kube-prometheus-stack \
  -n monitoring --create-namespace -f monitoring/values.yaml
kubectl apply -f monitoring/alerts.yaml
kubectl -n monitoring port-forward svc/monitoring-grafana 3000:80
kubectl -n monitoring port-forward svc/monitoring-kube-prometheus-prometheus 9090:9090
```

- **Metrics collected**: container CPU and memory (kubelet/cAdvisor), deployment availability
  (kube-state-metrics), node resources (node-exporter).
- **Dashboard**: *Kubernetes / Compute Resources / Namespace (Pods)*, namespace `default`.
- **Service availability**: `kube_deployment_status_replicas_available{namespace="default"}`.
- **Alerts** ([`monitoring/alerts.yaml`](../monitoring/alerts.yaml)): `PredictionApiDown`,
  `InferenceServiceDown`, `PostgresDown`, `PodHighMemory`, `PodRestartingOften`.

![Grafana CPU and memory per pod](screenshots/51_grafana_namespace_pods.png)
![Prometheus availability query](screenshots/50_prometheus_availability.png)

**Alert demo**: `kubectl scale deployment prediction-api --replicas=0` → after about 1-2 minutes
`PredictionApiDown` is **Firing**; scaling back to 1 resolves it.

![Scale to 0](screenshots/43_scale_to_zero.png)
![Alert firing](screenshots/45_prometheus_alert_firing.png)
![Alert in the API](screenshots/46_alert_firing_api.png)
![Scale back to 1](screenshots/47_scale_back_to_1.png)

## 5. Troubleshooting notes

| Problem | Cause | Fix |
|---|---|---|
| `ImagePullBackOff` | Image missing or private on Docker Hub | Push the image / make the repository public |
| Readiness/liveness probe failed at start | Model loads slowly | `startupProbe` on `inference-service` |
| `rollout status` timed out in Jenkins | Slow start on a loaded machine | Rollout timeout raised to 420 s |
| `psycopg2-binary` build fails in Jenkins | No wheel for the system Python | Build venvs with `python3.12` |
| `kubectl` not found for Jenkins | Installed in the user's `~/.local/bin` | Copied to `/usr/local/bin` |
