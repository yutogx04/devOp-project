pipeline {
    agent any
    environment {
        DOCKERHUB_USER = 'your-dockerhub-username'
        API_IMAGE = "${DOCKERHUB_USER}/mlops-prediction-api" 
        INFERENCE_IMAGE = "${DOCKERHUB_USER}/mlops-inference-service" 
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
                """
            }
        }
        stage('Install Dependencies') {
            steps {
                sh '''
                    cd inference-service && pip install -r requirements.txt
                    cd ../prediction-api && pip install -r requirements.txt
                '''
            }
        }
        stage('Run Tests') {
            steps {
                sh '''
                    docker run --rm ${API_IMAGE}:${IMAGE_TAG} python -m pytest tests/ -v --tb=short
                    docker build -t ${INFERENCE_IMAGE}:${IMAGE_TAG} python -m pytest tests/test_health.py -v --tb=short
                '''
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
    }
}
