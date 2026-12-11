pipeline {
    agent any

    // Triggered automatically by a push to GitHub (webhook) or, as a fallback
    // when Jenkins is not reachable from the internet, by polling every 2 minutes.
    triggers {
        githubPush()
        pollSCM('H/2 * * * *')
    }

    options {
        timestamps()
        disableConcurrentBuilds()
    }

    environment {
        DOCKERHUB_USER  = 'yutogx04'
        API_IMAGE       = "${DOCKERHUB_USER}/mlops-prediction-api"
        INFERENCE_IMAGE = "${DOCKERHUB_USER}/mlops-inference-service"
        K8S_NAMESPACE   = 'default'
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
                script {
                    // Version = build number + short commit id, e.g. 12-a1b2c3d
                    def commit = sh(script: 'git rev-parse --short=7 HEAD', returnStdout: true).trim()
                    env.IMAGE_TAG = "${env.BUILD_NUMBER}-${commit}"
                }
                echo "Image tag for this build: ${env.IMAGE_TAG}"
            }
        }

        stage('Build') {
            steps {
                // One virtualenv per service, dependencies installed from requirements.txt
                sh '''
                    for svc in prediction-api inference-service; do
                        python3.12 -m venv --clear $svc/.venv
                        $svc/.venv/bin/pip install --quiet --upgrade pip
                        $svc/.venv/bin/pip install --quiet -r $svc/requirements.txt
                    done
                '''
            }
        }

        stage('Test') {
            // A failing test fails the build here, so the stages below never run
            // and nothing is pushed or deployed.
            steps {
                sh '''
                    cd prediction-api  && .venv/bin/python -m pytest tests/ -v
                    cd ../inference-service && .venv/bin/python -m pytest tests/ -v
                '''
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

        stage('Tag Images') {
            steps {
                // The version tag (build-commit) is the one deployed; latest is only a convenience alias.
                sh """
                    docker tag ${API_IMAGE}:${IMAGE_TAG} ${API_IMAGE}:latest
                    docker tag ${INFERENCE_IMAGE}:${IMAGE_TAG} ${INFERENCE_IMAGE}:latest
                """
            }
        }

        stage('Push Images') {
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

        stage('Deploy') {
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
                                \$f | kubectl apply -n ${K8S_NAMESPACE} -f -
                        done
                        kubectl rollout status -n ${K8S_NAMESPACE} deployment/inference-service --timeout=180s
                        kubectl rollout status -n ${K8S_NAMESPACE} deployment/prediction-api --timeout=180s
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
            """
        }
    }
}
