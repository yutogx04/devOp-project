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
        AUTH_IMAGE = "${DOCKERHUB_USER}/mlops-inference-service" 
        GUI_IMAGE = "${DOCKERHUB_USER}/mlops-gui-service" 
        IMAGE_TAG = "${env.BUILD_NUMBER}-${env.GIT_COMMIT?.take(7) ?: 'latest'}"
        K8S_NAMESPACE = 'default'
        IMAGE_NAME = 'devOp-project'
        CONTAINER_NAME = 'cd/ci-container'
        APP_PORT = '8081'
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
                    docker build -t ${AUTH_IMAGE}:${IMAGE_TAG} ./inference-service
                    docker build -t ${GUI_IMAGE}:${IMAGE_TAG} ./inference-service
                """
            }
        }
        stage('Tag Images') {
            steps {
                sh """
                    docker tag ${API_IMAGE}:${IMAGE_TAG} ${API_IMAGE}:latest
                    docker tag ${INFERENCE_IMAGE}:${IMAGE_TAG} ${INFERENCE_IMAGE}:latest
                    docker tag ${AUTH_IMAGE}:${IMAGE_TAG} ${INFERENCE_IMAGE}:latest
                    docker tag ${GUI_IMAGE}:${IMAGE_TAG} ${INFERENCE_IMAGE}:latest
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
                                \$f | kubectl apply -n ${K8S_NAMESPACE} -f -
                        done
                        kubectl rollout status -n ${K8S_NAMESPACE} deployment/inference-service --timeout=420s
                        kubectl rollout status -n ${K8S_NAMESPACE} deployment/prediction-api --timeout=420s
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
