pipeline {
    agent any
    environment {
        DOCKERHUB_USER = 'yutogx04'
        API_IMAGE = "${DOCKERHUB_USER}/mlops-prediction-api"
        INFERENCE_IMAGE = "${DOCKERHUB_USER}/mlops-inference-service"
        IMAGE_TAG = "${env.BUILD_NUMBER}-${env.GIT_COMMIT?.take(7) ?: 'latest'}"
        K8S_NAMESPACE = 'mlops'
        K8S_MANIFEST_DIR = 'k8s'
        API_DEPLOYMENT = 'prediction-api'
        INFERENCE_DEPLOYMENT = 'inference-service'
    }
    stages {
        stage('Checkout') {
            steps {
                checkout scm
                echo "Checked out branch: ${env.BRANCH_NAME ?: 'main'}"
            }
        }
        stage('Build Docker Images') {
            steps {
                sh """
                    docker build -t ${API_IMAGE}:${IMAGE_TAG} ./prediction-api
                    docker build -t ${INFERENCE_IMAGE}:${IMAGE_TAG} ./inference-service
                """
            }
        }
        stage('Run Tests') {
            steps {
                sh '''
                    set -eu
                    for svc in "inference-service:${INFERENCE_IMAGE}" "prediction-api:${API_IMAGE}"; do
                        dir="${svc%%:*}"
                        img="${svc#*:}:${IMAGE_TAG}"
                        echo "Running pytest for ${dir} inside ${img}..."
                        cid=$(docker create --user 0 -w /tmp -e PYTHONPATH=/app -e PYTHONDONTWRITEBYTECODE=1 "${img}" \
                            python -m pytest /tmp/tests -v --tb=short -p no:cacheprovider)
                        docker cp "./${dir}/tests" "${cid}:/tmp"
                        status=0
                        docker start -a "${cid}" || status=$?
                        docker rm -f "${cid}" >/dev/null 2>&1 || true
                        if [ "${status}" -ne 0 ]; then
                            echo "Tests failed for ${dir} (exit code ${status}). Aborting pipeline."
                            exit "${status}"
                        fi
                    done
                '''
            }
        }
        stage('Tag Images') {
            steps {
                sh """
                    docker tag ${API_IMAGE}:${IMAGE_TAG} ${API_IMAGE}:latest
                    docker tag ${INFERENCE_IMAGE}:${IMAGE_TAG} ${INFERENCE_IMAGE}:latest
                """
            }
        }
        stage('Push to Registry') {
            steps {
            withCredentials([usernamePassword(
                credentialsId: 'REGISTRY_CREDENTIALS',
                usernameVariable: 'DOCKER_USER',
                passwordVariable: 'DOCKER_PASS'
            )]) {
                sh """
                    echo \$DOCKER_PASS | docker login -u \$DOCKER_USER --password-stdin
                    docker push ${API_IMAGE}:${IMAGE_TAG}
                    docker push ${API_IMAGE}:latest
                    docker push ${INFERENCE_IMAGE}:${IMAGE_TAG}
                    docker push ${INFERENCE_IMAGE}:latest
                    docker logout
                """
                }
            }
        }
        stage('Deploy to Kubernetes') {
            steps {
                sh '''
                    set -eu
                    if [ ! -d "${K8S_MANIFEST_DIR}" ]; then
                        echo "ERROR: Kubernetes manifests directory '${K8S_MANIFEST_DIR}/' not found."
                        exit 1
                    fi

                    kubectl create namespace "${K8S_NAMESPACE}" --dry-run=client -o yaml | kubectl apply -f -
                    kubectl apply -f "${K8S_MANIFEST_DIR}/" -n "${K8S_NAMESPACE}"

                    kubectl set image "deployment/${INFERENCE_DEPLOYMENT}" "*=${INFERENCE_IMAGE}:${IMAGE_TAG}" -n "${K8S_NAMESPACE}"
                    kubectl set image "deployment/${API_DEPLOYMENT}" "*=${API_IMAGE}:${IMAGE_TAG}" -n "${K8S_NAMESPACE}"

                    kubectl rollout status "deployment/${INFERENCE_DEPLOYMENT}" -n "${K8S_NAMESPACE}" --timeout=120s
                    kubectl rollout status "deployment/${API_DEPLOYMENT}" -n "${K8S_NAMESPACE}" --timeout=120s

                    kubectl get pods,svc -n "${K8S_NAMESPACE}"
                '''
            }
        }
    }
    post {
        success {
            echo "Pipeline completed successfully. Deployed version: ${IMAGE_TAG}"
        }
        failure {
            echo 'Pipeline failed. Deployment was aborted — check the failing stage.'
        }
        always {
            sh '''
                docker rmi "${API_IMAGE}:${IMAGE_TAG}" || true
                docker rmi "${API_IMAGE}:latest" || true
                docker rmi "${INFERENCE_IMAGE}:${IMAGE_TAG}" || true
                docker rmi "${INFERENCE_IMAGE}:latest" || true
            '''
        }
    }
}
