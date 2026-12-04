// =============================================================================
// EFREI M2 DE2 — Real-Time Urban Mobility Intelligence
// Pipeline CI/CD complet (8 étapes conformes au cahier des charges, section 5.5)
//
// Credentials Jenkins requis (sans aucun secret en dur dans Git) :
//   1. dockerhub-credentials : Username with password (Docker Hub)
//   2. sonarqube-token       : Secret text (Token projet SonarQube)
//   3. vm-ssh-key            : SSH Username with private key (accès VM Linux K3s)
// =============================================================================

pipeline {
    agent any

    parameters {
        string(name: 'GIT_BRANCH', defaultValue: 'dev', description: 'Branche Git à construire')
        string(name: 'DOCKERHUB_USER', defaultValue: 'deryakeskin', description: 'Identifiant Docker Hub')
        string(name: 'SONAR_URL', defaultValue: 'http://sonarqube:9000', description: 'URL du serveur SonarQube')
        string(name: 'DEPLOY_HOST', defaultValue: '172.28.8.253', description: 'Adresse IP ou hostname de la VM Linux K3s (laisser vide pour sauter le déploiement distant)')
        string(name: 'DEPLOY_USER', defaultValue: 'kdery', description: 'Utilisateur SSH sur la VM Linux K3s')
        booleanParam(name: 'SKIP_DEPLOY', defaultValue: false, description: 'Ignorer les étapes de déploiement et vérification K8s')
    }

    environment {
        SONAR_PROJECT_KEY = 'efrei-real-time-urban-mobility'
        K8S_NAMESPACE     = 'urban-mobility'
        PYTHON_BIN        = 'python3'
    }

    options {
        timestamps()
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '15'))
    }

    stages {
        stage('1. Checkout') {
            steps {
                checkout scm
                script {
                    env.GIT_COMMIT_SHORT = sh(
                        script: 'git rev-parse --short HEAD',
                        returnStdout: true
                    ).trim()
                    env.IMAGE_TAG = "${env.BUILD_NUMBER}-${env.GIT_COMMIT_SHORT}"
                    echo "Build #${env.BUILD_NUMBER} | Branche: ${params.GIT_BRANCH} | Commit: ${env.GIT_COMMIT_SHORT} | Tag: ${env.IMAGE_TAG}"
                }
            }
        }

        stage('2. Préparation') {
            steps {
                sh '''
                    set -e
                    ${PYTHON_BIN} --version
                    rm -rf .venv-ci
                    ${PYTHON_BIN} -m venv .venv-ci
                    .venv-ci/bin/pip install --upgrade pip
                    .venv-ci/bin/pip install -r requirements.txt
                '''
            }
        }

        stage('3. Tests & Couverture') {
            steps {
                sh '''
                    set -e
                    .venv-ci/bin/pytest \
                        --cov \
                        --cov-fail-under=80 \
                        --cov-report=term-missing \
                        --cov-report=xml:coverage.xml \
                        --junitxml=test-results.xml
                '''
            }
        }

        stage('4. Analyse SonarQube & Quality Gate') {
            steps {
                withCredentials([string(credentialsId: 'sonarqube-token', variable: 'SONAR_TOKEN')]) {
                    sh '''
                        set -e
                        sonar-scanner \
                            -Dsonar.host.url="${SONAR_URL}" \
                            -Dsonar.login="${SONAR_TOKEN}" \
                            -Dsonar.projectVersion="${IMAGE_TAG}"

                        # Attente et validation stricte du Quality Gate (bloque le pipeline en cas d'échec)
                        CE_TASK_URL=$(grep '^ceTaskUrl=' .scannerwork/report-task.txt | cut -d'=' -f2-)
                        echo "Suivi de la tâche SonarQube : ${CE_TASK_URL}"

                        ANALYSIS_ID=""
                        for i in $(seq 1 30); do
                            TASK_JSON=$(curl -fsS -u "${SONAR_TOKEN}:" "${CE_TASK_URL}")
                            STATUS=$(echo "${TASK_JSON}" | python3 -c "import sys,json; print(json.load(sys.stdin)['task']['status'])")
                            echo "Tentative ${i}/30 — Statut tâche SonarQube : ${STATUS}"
                            if [ "${STATUS}" = "SUCCESS" ]; then
                                ANALYSIS_ID=$(echo "${TASK_JSON}" | python3 -c "import sys,json; print(json.load(sys.stdin)['task']['analysisId'])")
                                break
                            elif [ "${STATUS}" = "FAILED" ] || [ "${STATUS}" = "CANCELED" ]; then
                                echo "Erreur : l'analyse SonarQube a échoué (${STATUS})."
                                exit 1
                            fi
                            sleep 3
                        done

                        if [ -z "${ANALYSIS_ID}" ]; then
                            echo "Timeout en attendant la fin de l'analyse SonarQube."
                            exit 1
                        fi

                        QG_JSON=$(curl -fsS -u "${SONAR_TOKEN}:" "${SONAR_URL}/api/qualitygates/project_status?analysisId=${ANALYSIS_ID}")
                        QG_STATUS=$(echo "${QG_JSON}" | python3 -c "import sys,json; print(json.load(sys.stdin)['projectStatus']['status'])")
                        echo "Statut Quality Gate SonarQube : ${QG_STATUS}"
                        if [ "${QG_STATUS}" != "OK" ]; then
                            echo "QUALITY GATE ECHOUE (${QG_STATUS}) — Pipeline bloqué !"
                            echo "${QG_JSON}"
                            exit 1
                        fi
                    '''
                }
            }
        }

        stage('5. Build Docker') {
            steps {
                sh '''
                    set -e
                    docker build -f docker/Dockerfile.backend \
                        -t "${DOCKERHUB_USER}/urban-mobility-backend:${IMAGE_TAG}" \
                        -t "${DOCKERHUB_USER}/urban-mobility-backend:latest" .

                    docker build -f docker/Dockerfile.frontend \
                        -t "${DOCKERHUB_USER}/urban-mobility-frontend:${IMAGE_TAG}" \
                        -t "${DOCKERHUB_USER}/urban-mobility-frontend:latest" .

                    docker build -f docker/Dockerfile.etl \
                        -t "${DOCKERHUB_USER}/urban-mobility-etl:${IMAGE_TAG}" \
                        -t "${DOCKERHUB_USER}/urban-mobility-etl:latest" .
                '''
            }
        }

        stage('6. Publication Docker Hub') {
            steps {
                withCredentials([usernamePassword(
                    credentialsId: 'dockerhub-credentials',
                    usernameVariable: 'DH_USER',
                    passwordVariable: 'DH_PASS'
                )]) {
                    sh '''
                        set -e
                        echo "${DH_PASS}" | docker login -u "${DH_USER}" --password-stdin

                        docker push "${DOCKERHUB_USER}/urban-mobility-backend:${IMAGE_TAG}"
                        docker push "${DOCKERHUB_USER}/urban-mobility-backend:latest"

                        docker push "${DOCKERHUB_USER}/urban-mobility-frontend:${IMAGE_TAG}"
                        docker push "${DOCKERHUB_USER}/urban-mobility-frontend:latest"

                        docker push "${DOCKERHUB_USER}/urban-mobility-etl:${IMAGE_TAG}"
                        docker push "${DOCKERHUB_USER}/urban-mobility-etl:latest"

                        docker logout
                    '''
                }
            }
        }

        stage('7. Déploiement Kubernetes (VM Linux / VPS)') {
            when {
                expression { return !params.SKIP_DEPLOY && params.DEPLOY_HOST?.trim() }
            }
            steps {
                withCredentials([sshUserPrivateKey(
                    credentialsId: 'vm-ssh-key',
                    keyFileVariable: 'SSH_KEY_FILE',
                    usernameVariable: 'SSH_USER_CRED'
                )]) {
                    sh '''
                        set -e
                        REMOTE_USER="${DEPLOY_USER:-$SSH_USER_CRED}"
                        KEY_CLEAN="/tmp/jenkins_deploy_key_$$"
                        trap 'rm -f "${KEY_CLEAN}"' EXIT
                        tr -d '\r' < "${SSH_KEY_FILE}" > "${KEY_CLEAN}"
                        printf '\n' >> "${KEY_CLEAN}"
                        chmod 600 "${KEY_CLEAN}"
                        SSH_OPTS="-i ${KEY_CLEAN} -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null"

                        ssh ${SSH_OPTS} "${REMOTE_USER}@${DEPLOY_HOST}" "mkdir -p ~/urban-mobility-deploy/k8s ~/urban-mobility-deploy/monitoring/grafana/dashboards ~/urban-mobility-deploy/scripts"
                        scp ${SSH_OPTS} -r k8s/* "${REMOTE_USER}@${DEPLOY_HOST}:~/urban-mobility-deploy/k8s/"
                        scp ${SSH_OPTS} monitoring/grafana/dashboards/urban-mobility-ops.json "${REMOTE_USER}@${DEPLOY_HOST}:~/urban-mobility-deploy/monitoring/grafana/dashboards/"
                        scp ${SSH_OPTS} scripts/deploy_k8s.sh "${REMOTE_USER}@${DEPLOY_HOST}:~/urban-mobility-deploy/scripts/"

                        ssh ${SSH_OPTS} "${REMOTE_USER}@${DEPLOY_HOST}" \
                            "sed -i 's/\r$//' ~/urban-mobility-deploy/scripts/deploy_k8s.sh && \
                             chmod +x ~/urban-mobility-deploy/scripts/deploy_k8s.sh && \
                             DOCKERHUB_USER='${DOCKERHUB_USER}' IMAGE_TAG='${IMAGE_TAG}' \
                             ~/urban-mobility-deploy/scripts/deploy_k8s.sh"
                    '''
                }
            }
        }

        stage('8. Vérification post-déploiement') {
            when {
                expression { return !params.SKIP_DEPLOY && params.DEPLOY_HOST?.trim() }
            }
            steps {
                withCredentials([sshUserPrivateKey(
                    credentialsId: 'vm-ssh-key',
                    keyFileVariable: 'SSH_KEY_FILE',
                    usernameVariable: 'SSH_USER_CRED'
                )]) {
                    sh '''
                        set -e
                        REMOTE_USER="${DEPLOY_USER:-$SSH_USER_CRED}"
                        KEY_CLEAN="/tmp/jenkins_verify_key_$$"
                        trap 'rm -f "${KEY_CLEAN}"' EXIT
                        tr -d '\r' < "${SSH_KEY_FILE}" > "${KEY_CLEAN}"
                        printf '\n' >> "${KEY_CLEAN}"
                        chmod 600 "${KEY_CLEAN}"
                        SSH_OPTS="-i ${KEY_CLEAN} -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null"

                        ssh ${SSH_OPTS} "${REMOTE_USER}@${DEPLOY_HOST}" '
                            set -e
                            echo "=== Workloads Kubernetes (${K8S_NAMESPACE}) ==="
                            kubectl get pods,svc,statefulsets,pvc,cronjobs -n urban-mobility -o wide

                            echo "=== Vérification santé API FastAPI (NodePort 30800) ==="
                            curl -fsS http://127.0.0.1:30800/api/health
                            echo ""

                            echo "=== Vérification santé Dashboard Streamlit (NodePort 30851) ==="
                            curl -fsS http://127.0.0.1:30851/_stcore/health
                            echo ""

                            echo "=== Vérification cible Prometheus (NodePort 30900) ==="
                            curl -fsS http://127.0.0.1:30900/-/ready
                            echo ""
                        '
                    '''
                }
            }
        }
    }

    post {
        always {
            junit allowEmptyResults: true, testResults: 'test-results.xml'
            sh 'rm -rf .venv-ci'
        }
        success {
            echo "Pipeline terminé avec succès ! Images publiées : ${params.DOCKERHUB_USER}/urban-mobility-*:${env.IMAGE_TAG}"
        }
        failure {
            echo "Pipeline en échec — consultez les logs de l'étape concernée."
        }
    }
}
