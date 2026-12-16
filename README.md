# MLOps: Cloud-Native Machine Learning Model Serving Platform

A distributed, containerized machine learning serving platform built with FastAPI microservices, dynamic scikit-learn model loading (`ModelFactory`), JWT authentication, PostgreSQL persistence, optional S3-compatible object storage (Garage), Jenkins CI/CD, GitHub Actions security/quality gates, Kubernetes deployment (Minikube), and Prometheus/Grafana observability.

---

## Team Members & Responsibilities

| Member | GitHub | Role | Main Contributions |
|---|---|---|---|
| **Lehanine Faical** | [`@yutogx04`](https://github.com/yutogx04) | CI/CD & Quality Lead | Repository management, Jenkins pipeline (`Jenkinsfile`), Docker Hub image publishing, GitHub Actions (`python-app.yml`, `pylint.yml`, `sonarcloud.yml`) |
| **Amar Karour** | [`@Amar788kar`](https://github.com/Amar788kar) | Kubernetes & Monitoring Engineer | Minikube cluster setup, Kubernetes YAML manifests (`k8s/`), Helm `kube-prometheus-stack` & alerting rules (`monitoring/`), K8s & monitoring validation (`docs/`) |
| **Ali Matari** | [`@dwghg641`](https://github.com/dwghg641) | Containerization, ModelFactory & DevSecOps | Multi-stage Dockerfiles, `docker-compose.yml`, `.env.example`, `ModelFactory` pattern + SQL metadata sync, Prometheus `/metrics` endpoints, optional Garage S3 backend, Trivy CI (`trivy.yml`), README & final technical report |
| **Riad Grabsi** | [`@Rgrabsi`](https://github.com/Rgrabsi) | Backend API & Auth Developer | Core `inference-service` and `prediction-api` services, JWT `auth-service` (`auth-service/`), user-scoped prediction history, unit tests |
| **Salim Bougandoura** | [`@salimKali`](https://github.com/salimKali) | Database & Frontend Developer | PostgreSQL schema (`dbinit.sql`), `Model` SQLAlchemy table integration, Nginx web dashboard (`gui/` with login, registration, model selection & live history) |

---

## Application Description & Functionalities

The platform exposes scikit-learn Iris classification models (`iris_rf:1.0.0` Random Forest and `iris_logreg:1.0.0` Logistic Regression) through an authenticated REST gateway backed by persistent database logging and dynamic on-demand model loading:

- **Web GUI (`gui`)**: Responsive Nginx-hosted UI (`index.html`, `login.html`, `register.html`) with sliders/presets, dynamic model selector dropdown, JWT login/registration, and live prediction history.
- **Authentication Service (`auth-service`)**: Handles user registration (`bcrypt` hashing), OAuth2 password login issuing HS256 JWT tokens (`/auth/register`, `/auth/login`, `/auth/me`, `/auth/health`).
- **Prediction API (`prediction-api`)**: Public REST gateway (`/health`, `/models`, `/models/load`, `/predict`, `/predictions`, `/metrics`, Swagger `/docs`). Verifies JWT tokens, proxies model management to `inference-service`, measures latency, resolves `models.id`, and stores user-scoped prediction records in PostgreSQL.
- **ML Inference Service (`inference-service`)**: Implements the **Factory Pattern** (`ModelFactory`, `BaseMLModel`, `SklearnClassifierModel`, `SklearnRegressorModel`) with SQL metadata synchronization (`SqlModelRegistry`), lazy on-demand loading, thread-safe caching, explicit load/unload endpoints (`/models`, `/models/register`, `/models/load`, `/models/unload`, `/model-info`, `/predict`, `/metrics`), and optional S3-compatible artifact caching via Garage (`MinioModelStore`).
- **PostgreSQL (`postgres`)**: Persists `users`, `models` (`name`, `version`, `n_features`, `file_path`), and `predictions` (`user_id`, `model_id`, `features`, `prediction`, `latency_ms`) initialized via `dbinit.sql`.
- **Monitoring & Security (Bonus Extensions)**:
  - Custom Prometheus metrics (`ml_predictions_total`, `ml_prediction_duration_seconds`, `ml_model_loads_total`) plus HTTP request instrumentation at `/metrics`.
  - Kubernetes cluster observability and alerts using `kube-prometheus-stack` (Prometheus, Alertmanager, Grafana).
  - Container image vulnerability scanning via GitHub Actions Trivy matrix (`trivy.yml`).

---

## Technologies Used

| Layer | Technologies |
|---|---|
| **Backend & ML** | Python 3.12, FastAPI, Uvicorn, Pydantic v2, Scikit-learn 1.5.2, Joblib, HTTPX |
| **Auth & Security** | PyJWT (HS256), Passlib (`bcrypt`), Trivy (`aquasecurity/trivy-action`), SonarCloud |
| **Frontend** | Nginx (`nginx:stable-alpine`), HTML5, CSS3, Vanilla JS |
| **Database & Storage** | PostgreSQL 16 (`postgres:16-alpine`), SQLAlchemy 2.0, Garage (`dxflrs/garage:v2.6.0` S3 API), MinIO Python SDK |
| **Containers & CI/CD** | Docker (multi-stage builds, non-root `appuser`), Docker Compose, Jenkins, Docker Hub, GitHub Actions (`pytest`, `flake8`, `pylint`) |
| **Orchestration & Monitoring** | Kubernetes (Minikube), Helm, Prometheus, Alertmanager, Grafana |

---

## Architecture Diagram

### Runtime & Service Communication

```text
                      +-----------------------------------+
                      |   User / Browser / API Client     |
                      +-----------------+-----------------+
                                        |
              +-------------------------+-------------------------+
              | HTTP :8080 (Compose)                              | HTTP :8000 (Compose)
              | NodePort :30081 (K8s)                             | NodePort :30080 (K8s)
              v                                                   v
+-------------+-------------+                       +-------------+-------------+
|       gui (Nginx)         |  /api/* (Bearer JWT)  |      prediction-api         |
|  index/login/register     +---------------------->|  FastAPI :8000 (/metrics)   |
+-------------+-------------+                       +------+------+------+--------+
              |                                            |      |      |
              | /auth/*                                    |      |      | HTTP :8001
              v                                            |      |      v
+-------------+-------------+                              |      | +----+-------------------+
|       auth-service        |  reads/writes users          |      | |   inference-service      |
|  FastAPI :8002 (JWT)      +------------------------------+------+>|   FastAPI :8001 (/metrics)|
+---------------------------+                              |        |   ModelFactory (.joblib) |
                                                           |        +------+---------+---------+
                                                           v               |         |
                                                  +--------+--------+      |         | (Optional S3
                                                  |   postgres:16   |<-----+         |  profile)
                                                  |  users, models, |                v
                                                  |   predictions   |       +--------+--------+
                                                  | (PVC in K8s)    |       |  garage (S3)    |
                                                  +-----------------+       |  :3900 / :9000  |
                                                                            +-----------------+
```

### Automated CI/CD & Observability Flow

```text
  GitHub (main) ---> GitHub Actions (flake8 + pytest + Pylint + SonarCloud + Trivy scan)
       |
       +---> Jenkins Webhook / PollSCM
                |--> 1. Checkout
                |--> 2. Build Docker Images (prediction-api, inference-service, auth-service, gui)
                |--> 3. Test (pytest in ephemeral containers — failure aborts pipeline)
                |--> 4. Tag Images (<BUILD_NUMBER>-<SHORT_SHA> and :latest)
                |--> 5. Push to Docker Hub (yutogx04/mlops-*)
                +--> 6. Deploy to Kubernetes (kubectl apply k8s/ + rollout status)
                           |
                           v
                  Minikube + kube-prometheus-stack (Prometheus + Alertmanager + Grafana)
```

---

## Repository Structure

```text
.
├── .github/workflows/       # CI pipelines: python-app.yml, pylint.yml, sonarcloud.yml, trivy.yml
├── auth-service/            # JWT authentication microservice (port 8002)
├── inference-service/       # Scikit-learn ML service + ModelFactory + MinioModelStore (port 8001)
├── prediction-api/          # Public REST gateway + SQLAlchemy models + /metrics (port 8000)
├── gui/                     # Nginx reverse proxy & Iris classifier web UI (port 8080)
├── k8s/                     # Kubernetes manifests (ConfigMap, Postgres PVC, Deployments, Services)
├── monitoring/              # Helm values.yaml & PrometheusRule alerts.yaml for kube-prometheus-stack
├── garage-server/           # Garage single-node S3 config (optional object-storage profile)
├── docs/                    # Kubernetes & monitoring walkthrough and verification screenshots
├── dbinit.sql               # PostgreSQL schema & default model seed data
├── docker-compose.yml       # Local multi-container stack (+ optional object-storage profile)
├── .env.example             # Environment variable template
└── Jenkinsfile              # Automated Jenkins CI/CD pipeline
```

---

## Installation & Local Execution (Without Docker)

### Prerequisites

- Python 3.12 (`pip`)
- Git

### 1. Clone the Repository & Install Dependencies

```bash
git clone https://github.com/yutogx04/devOp-project.git
cd devOp-project

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install --upgrade pip flake8 pytest
pip install -r inference-service/requirements.txt
pip install -r prediction-api/requirements.txt
pip install -r auth-service/requirements.txt
```

### 2. Run Automated Tests Locally

```bash
(cd auth-service      && PYTHONPATH=. python -m pytest tests/ -v --tb=short)
(cd inference-service && PYTHONPATH=. python -m pytest tests/ -v --tb=short)
(cd prediction-api    && PYTHONPATH=. python -m pytest tests/ -v --tb=short)
```

### 3. Train Model Artifacts & Start Services Manually

```bash
# Train versioned models (iris_rf:1.0.0 and iris_logreg:1.0.0)
(cd inference-service && python train_model.py)

# Terminal 1 - Auth service (:8002)
(cd auth-service && DATABASE_URL=sqlite:///./local.db uvicorn app.main:app --port 8002)

# Terminal 2 - Inference service (:8001)
(cd inference-service && uvicorn app.main:app --port 8001)

# Terminal 3 - Prediction API (:8000)
(cd prediction-api && DATABASE_URL=sqlite:///./local.db INFERENCE_URL=http://localhost:8001 uvicorn app.main:app --port 8000)
```

---

## Docker Compose Deployment Instructions

### 1. Configure Environment Variables

```bash
cp .env.example .env
```

> **Note:** If port `8080` is already used on your host (for example by a local Jenkins server), set `GUI_PORT=8081` in `.env` before starting Compose.

### 2. Start the Full Platform

```bash
docker compose up --build -d
docker compose ps
```

| Service | Local URL | Purpose |
|---|---|---|
| **Web GUI** | `http://localhost:8080` *(or `$GUI_PORT`)* | Registration, login, model selection, predictions & history |
| **Prediction API (Swagger)** | `http://localhost:8000/docs` | Public REST API & `/metrics` |
| **Inference Service** | `http://localhost:8001/docs` | `ModelFactory` inference service & `/metrics` |
| **Auth Service** | `http://localhost:8002/docs` | JWT auth service |
| **PostgreSQL** | `localhost:5432` | Persistent storage (`postgres_data` volume) |

### 3. Quick API Walkthrough (`curl`)

```bash
# 1. Register and obtain a JWT token
curl -X POST http://localhost:8002/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"demo@example.com","password":"password123"}'

TOKEN=$(curl -s -X POST http://localhost:8002/auth/login \
  -d "username=demo@example.com&password=password123" | python3 -c "import sys,json;print(json.load(sys.stdin)['access_token'])")

# 2. List available models (loaded vs on-disk)
curl http://localhost:8000/models

# 3. Dynamically load iris_logreg and run predictions
curl -X POST http://localhost:8000/models/load \
  -H "Content-Type: application/json" \
  -d '{"model_name":"iris_logreg","version":"1.0.0"}'

curl -X POST http://localhost:8000/predict \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"features":[5.1,3.5,1.4,0.2],"model_name":"iris_logreg","version":"1.0.0"}'

# 4. Query user-scoped prediction history
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/predictions
```

### 4. Optional Garage S3 Object Storage Profile

To load/cache `.joblib` artifacts through the local Garage S3-compatible server (`dxflrs/garage:v2.6.0`), set `MODEL_STORAGE_BACKEND=minio` in `.env` and start with the `object-storage` profile (local development only):

```bash
MODEL_STORAGE_BACKEND=minio docker compose --profile object-storage up --build -d
```

To stop services (`-v` also removes volumes):

```bash
docker compose down
```

---

## Jenkins CI/CD Pipeline Description

The [`Jenkinsfile`](Jenkinsfile) automates testing, multi-service containerization, Docker Hub publishing, and Kubernetes rollout on pushes to `main` (via `githubPush()` webhook or `pollSCM('H/2 * * * *')`):

1. **Checkout**: Pulls source from GitHub and generates version tag `IMAGE_TAG = "${BUILD_NUMBER}-${GIT_COMMIT}"`.
2. **Build Docker Images**: Builds multi-stage images for `prediction-api`, `inference-service`, `auth-service`, and `gui`.
3. **Test**: Executes `pytest` inside ephemeral containers for `inference-service`, `prediction-api`, and `auth-service`. Any failing test immediately aborts the pipeline and prevents tagging, pushing, and deploying.
4. **Tag Images**: Tags each built image with both `${IMAGE_TAG}` (traceable build-commit tag) and `:latest`.
5. **Push to Registry**: Authenticates with Jenkins credential `REGISTRY_CREDENTIALS` and pushes all 4 images to Docker Hub (`yutogx04/mlops-*`).
6. **Deploy to Kubernetes**: Uses Jenkins credential `KUBECONFIG_CREDENTIALS` (`Secret file`) to substitute `${IMAGE_TAG}` into `k8s/*.yaml`, apply manifests via `kubectl apply`, verify rollouts via `kubectl rollout status` for all deployments, and inspect pods.
7. **Post Cleanup**: Removes temporary version-tagged local images in `always`.

Complementing Jenkins, GitHub Actions runs on pushes/PRs:
- [`.github/workflows/python-app.yml`](.github/workflows/python-app.yml): `flake8` + `pytest` across all 3 Python services.
- [`.github/workflows/pylint.yml`](.github/workflows/pylint.yml): Pylint static analysis across all 3 Python services.
- [`.github/workflows/sonarcloud.yml`](.github/workflows/sonarcloud.yml): SonarCloud static code analysis (when `SONAR_TOKEN` is configured).
- [`.github/workflows/trivy.yml`](.github/workflows/trivy.yml): Trivy vulnerability scanning (`CRITICAL,HIGH`) for all 6 stack images.

---

## Kubernetes Deployment Instructions

Full cluster walkthrough and screenshots are documented in [`k8s/README.md`](k8s/README.md), [`monitoring/README.md`](monitoring/README.md), and [`docs/README.md`](docs/README.md).

### 1. Start Minikube & Create Cluster Secret

```bash
minikube start --driver=docker --cpus=2 --memory=4096
minikube addons enable metrics-server

kubectl create secret generic mlops-secret \
  --from-literal=POSTGRES_PASSWORD='<password>' \
  --from-literal=DATABASE_URL='postgresql://mlops:<password>@postgres:5432/mlops_db' \
  --from-literal=JWT_SECRET_KEY="$(openssl rand -hex 32)"
```

### 2. Deploy Manifests & Verify Pods

```bash
kubectl apply -f k8s/
kubectl get pods,svc,pvc,configmap,secret
kubectl rollout status deployment/prediction-api
```

Access external NodePort services:

```bash
minikube service gui --url              # Web UI (NodePort 30081)
minikube service prediction-api --url   # Public API & Swagger /docs (NodePort 30080)
```

### 3. Scaling, Self-Healing & Persistence Checks

```bash
# Scale stateless prediction-api to 2 replicas
kubectl scale deployment prediction-api --replicas=2
kubectl get pods -l app=prediction-api -o wide
kubectl get endpoints prediction-api

# Pod recovery & PostgreSQL PVC persistence
kubectl delete pod -l app=inference-service
kubectl delete pod -l app=postgres
kubectl get events --sort-by=.lastTimestamp | tail -10
```

### 4. Optional Prometheus & Grafana Monitoring

```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm install monitoring prometheus-community/kube-prometheus-stack \
  -n monitoring --create-namespace -f monitoring/values.yaml
kubectl apply -f monitoring/alerts.yaml

kubectl -n monitoring port-forward svc/monitoring-grafana 3000:80
kubectl -n monitoring port-forward svc/monitoring-kube-prometheus-prometheus 9090:9090
```

Prometheus alerts (`PredictionApiDown`, `InferenceServiceDown`, `PostgresDown`, `PodHighMemory`, `PodRestartingOften`) are defined in [`monitoring/alerts.yaml`](monitoring/alerts.yaml). Application-level metrics endpoints are exposed at `http://<pod-or-service>:8000/metrics` and `:8001/metrics` (`prometheus.io/scrape` annotations included on `prediction-api` and `inference-service`).
