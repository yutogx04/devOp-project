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
  --from-literal=DATABASE_URL='postgresql://mlops:<password>@postgres:5432/mlops_db'
```
Then:
```bash
kubectl apply -f k8s/
kubectl get pods,svc,pvc,configmap,secret
kubectl rollout status deployment/prediction-api
```

## 3. Demo checklist

**Access the app**
```bash
minikube service prediction-api --url          # e.g. http://192.168.49.2:30080
curl <url>/health
curl -X POST <url>/predict -H 'Content-Type: application/json' -d '{"features":[5.1,3.5,1.4,0.2]}'
curl <url>/predictions
# Swagger UI: <url>/docs
```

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
