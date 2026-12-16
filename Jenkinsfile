pipeline {
    agent any
    environment {
        DOCKERHUB_USER = 'yutogx04'
        API_IMAGE = "${DOCKERHUB_USER}/mlops-prediction-api" 
        INFERENCE_IMAGE = "${DOCKERHUB_USER}/mlops-inference-service" 
        AUTH_IMAGE = "${DOCKERHUB_USER}/mlops-inference-service" 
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
                """
            }
        }
        stage('Tag Images') {
            steps {
                sh """
                    docker tag ${API_IMAGE}:${IMAGE_TAG} ${API_IMAGE}:latest
                    docker tag ${INFERENCE_IMAGE}:${IMAGE_TAG} ${INFERENCE_IMAGE}:latest
                    docker tag ${AUTH_IMAGE}:${IMAGE_TAG} ${INFERENCE_IMAGE}:latest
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
                    docker logout
                """
                }
            }
        }
        stage('Deploy to Kubernetes') {
            steps {
              sh "echo TO-DO"
            }
        }
    }
    post {
        success {
            echo 'Pipeline completed successfully.'
        }
        failure {
            echo 'Pipeline failed. Check the stage that reported an error.'
        }
        always {
            sh """
                docker rmi ${API_IMAGE}:${IMAGE_TAG} || true
                docker rmi ${INFERENCE_IMAGE}:${IMAGE_TAG} || true
                docker rmi ${AUTH_IMAGE}:${IMAGE_TAG} || true
            """
        }
    }
}
