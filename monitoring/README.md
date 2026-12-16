# Monitoring: Prometheus + Grafana (optional extension, 3.7)

Stack: kube-prometheus-stack (Prometheus, Alertmanager, Grafana, kube-state-metrics, node-exporter).
Container CPU/memory come from the kubelet (cAdvisor); deployment availability from kube-state-metrics.

## Install
    sudo dnf -y install helm
    helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
    helm repo update
    helm install monitoring prometheus-community/kube-prometheus-stack \
      -n monitoring --create-namespace -f monitoring/values.yaml
    kubectl get pods -n monitoring -w
    kubectl apply -f monitoring/alerts.yaml

## Open the UIs (each command keeps running, use one terminal per UI)
    kubectl -n monitoring port-forward svc/monitoring-grafana 3000:80
    kubectl -n monitoring port-forward svc/monitoring-kube-prometheus-prometheus 9090:9090
    kubectl -n monitoring port-forward svc/monitoring-kube-prometheus-alertmanager 9093:9093

Grafana: http://localhost:3000  user admin, password:
    kubectl -n monitoring get secret monitoring-grafana -o jsonpath='{.data.admin-password}' | base64 -d; echo

## Dashboards (already provided by the chart)
- Kubernetes / Compute Resources / Namespace (Pods)  -> namespace "default": CPU and memory per pod
- Kubernetes / Compute Resources / Pod               -> one pod in detail
- Node Exporter / Nodes                              -> the Minikube node

## Useful PromQL (Prometheus > Graph)
    sum by (pod) (rate(container_cpu_usage_seconds_total{namespace="default",container!=""}[2m]))
    sum by (pod) (container_memory_working_set_bytes{namespace="default",container!=""})
    kube_deployment_status_replicas_available{namespace="default"}

## Alert demo
    kubectl scale deployment prediction-api --replicas=0
    # wait ~2 min: http://localhost:9090/alerts -> PredictionApiDown is FIRING (also in Alertmanager :9093)
    kubectl scale deployment prediction-api --replicas=1
