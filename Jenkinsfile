pipeline {
    agent any
    
    triggers {
        githubPush()
        pollSCM('H/2 * * * *')
    }

    options {
        timestamps()
        disableConcurrentBuilds()
    }
    
    environment {
        DOCKERHUB_USER = 'yutogx04'
        API_IMAGE = "${DOCKERHUB_USER}/mlops-prediction-api"
        INFERENCE_IMAGE = "${DOCKERHUB_USER}/mlops-inference-service"
        AUTH_IMAGE = "${DOCKERHUB_USER}/mlops-auth-service"
        GUI_IMAGE = "${DOCKERHUB_USER}/mlops-gui"
        IMAGE_TAG = "${env.BUILD_NUMBER}-${env.GIT_COMMIT?.take(7) ?: 'latest'}"
        K8S_NAMESPACE = 'default'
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
                    docker build -t ${AUTH_IMAGE}:${IMAGE_TAG} ./auth-service
                    docker build -t ${GUI_IMAGE}:${IMAGE_TAG} ./gui
                """
            }
        }
        stage('Test') {
            steps {
                sh '''
                    set -eu
                    for svc in \
                        "inference-service:${INFERENCE_IMAGE}" \
                        "prediction-api:${API_IMAGE}" \
                        "auth-service:${AUTH_IMAGE}"; do
                        dir="${svc%%:*}"
                        img="${svc#*:}:${IMAGE_TAG}"
                        echo "Running pytest for ${dir} inside ${img}..."
                        cid=$(docker create --user 0 -w /tmp -e PYTHONPATH=/app -e PYTHONDONTWRITEBYTECODE=1 "${img}" \
                            sh -c "if ! python -m pytest --version >/dev/null 2>&1; then pip install --no-cache-dir -q pytest==8.3.3; fi && python -m pytest /tmp/tests -v --tb=short -p no:cacheprovider")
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
                    docker tag ${AUTH_IMAGE}:${IMAGE_TAG} ${AUTH_IMAGE}:latest
                    docker tag ${GUI_IMAGE}:${IMAGE_TAG} ${GUI_IMAGE}:latest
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
                    docker push ${AUTH_IMAGE}:${IMAGE_TAG}
                    docker push ${AUTH_IMAGE}:latest
                    docker push ${GUI_IMAGE}:${IMAGE_TAG}
                    docker push ${GUI_IMAGE}:latest
                    docker logout
                """
                }
            }
        }
        
        stage('Deploy to Kubernetes') {
            when {
                expression { env.GIT_BRANCH == null || env.GIT_BRANCH ==~ /(origin\/)?main/ }
            }
            steps {
                // KUBECONFIG_CREDENTIALS = "Secret file" credential with the kubeconfig of the Minikube/k3s cluster
                withCredentials([file(credentialsId: 'KUBECONFIG_CREDENTIALS', variable: 'KUBECONFIG')]) {
                    sh """
                        # Render the manifests with the version tag built above, then apply them
                        for f in k8s/*.yaml; do
                            sed -e 's|${API_IMAGE}:latest|${API_IMAGE}:${IMAGE_TAG}|' \\
                                -e 's|${INFERENCE_IMAGE}:latest|${INFERENCE_IMAGE}:${IMAGE_TAG}|' \\
                                -e 's|${AUTH_IMAGE}:latest|${AUTH_IMAGE}:${IMAGE_TAG}|' \\
                                -e 's|${GUI_IMAGE}:latest|${GUI_IMAGE}:${IMAGE_TAG}|' \\
                                \$f | kubectl apply -n ${K8S_NAMESPACE} -f -
                        done
                        kubectl rollout status -n ${K8S_NAMESPACE} deployment/inference-service --timeout=420s
                        kubectl rollout status -n ${K8S_NAMESPACE} deployment/prediction-api --timeout=420s
                        kubectl rollout status -n ${K8S_NAMESPACE} deployment/gui --timeout=180s
                        if kubectl get deployment auth-service -n ${K8S_NAMESPACE} >/dev/null 2>&1; then
                            kubectl rollout status -n ${K8S_NAMESPACE} deployment/auth-service --timeout=180s
                        fi
                        kubectl get pods -n ${K8S_NAMESPACE} -o wide
                    """
                }
            }
        }
    }

    post {
        success { echo "Pipeline succeeded: ${env.IMAGE_TAG} deployed." }
        failure { echo 'Pipeline failed. Nothing was deployed after the failing stage.' }
        always {
            sh """
                docker rmi ${API_IMAGE}:${IMAGE_TAG} || true
                docker rmi ${INFERENCE_IMAGE}:${IMAGE_TAG} || true
                docker rmi ${AUTH_IMAGE}:${IMAGE_TAG} || true
                docker rmi ${GUI_IMAGE}:${IMAGE_TAG} || true
            """
        }
    }
}
