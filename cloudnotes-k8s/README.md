# CloudNotes – Cloud-Native Notes Platform

A learning portfolio project: FastAPI + PostgreSQL + Docker + Kubernetes (kind) on an Ubuntu EC2 instance.

## Features
- User registration and sign-in pages (`/register`, `/login`) with salted `scrypt` password hashing and PostgreSQL-backed `HttpOnly` sessions
- Strict per-user note isolation (users can only view, create, edit, and delete their own notes)
- Create, list and delete notes from a responsive browser UI
- REST API with FastAPI (`/docs`)
- PostgreSQL persistence using a Kubernetes PersistentVolumeClaim
- Kubernetes Deployment, ClusterIP and NodePort Services, ConfigMap, Secret, probes and resource requests/limits
- Two application replicas (sharing PostgreSQL sessions seamlessly)

> Learning/demo deployment, not a hardened production system. Do not store sensitive personal information. Set `COOKIE_SECURE: "true"` in `k8s/app-configmap.yaml` when serving behind HTTPS/TLS. For real production, use managed PostgreSQL, TLS, external secret management, migrations, backups, monitoring and a managed Kubernetes service.

## 1. Launch an EC2 instance
Use Ubuntu Server 24.04 LTS, x86_64, at least 4 GiB RAM recommended (8 GiB is more comfortable) and 20 GiB or more disk. kind runs Kubernetes nodes as Docker containers, so the instance needs enough RAM/disk.

In the EC2 Security Group, allow:
- TCP 22 from **your IP only** for SSH
- TCP 8080 from **your IP only** for the website
Do not expose PostgreSQL port 5432 or Kubernetes API port 6443 publicly.

Connect from your computer:
```bash
ssh -i your-key.pem ubuntu@EC2_PUBLIC_IP
```

## 2. Install Docker Engine
Run on the EC2 Ubuntu machine:
```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo ${UBUNTU_CODENAME:-$VERSION_CODENAME}) stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
sudo usermod -aG docker $USER
newgrp docker
docker run --rm hello-world
```

If `newgrp docker` does not refresh permissions, log out and SSH in again. Confirm `docker ps` works without sudo.

## 3. Install kubectl
```bash
sudo apt-get update
sudo apt-get install -y apt-transport-https ca-certificates curl
sudo mkdir -p -m 755 /etc/apt/keyrings
curl -fsSL https://pkgs.k8s.io/core:/stable:/v1.34/deb/Release.key | sudo gpg --dearmor -o /etc/apt/keyrings/kubernetes-apt-keyring.gpg
sudo chmod 644 /etc/apt/keyrings/kubernetes-apt-keyring.gpg
echo 'deb [signed-by=/etc/apt/keyrings/kubernetes-apt-keyring.gpg] https://pkgs.k8s.io/core:/stable:/v1.34/deb/ /' | sudo tee /etc/apt/sources.list.d/kubernetes.list
sudo apt-get update
sudo apt-get install -y kubectl
kubectl version --client
```

## 4. Install kind
```bash
ARCH=$(dpkg --print-architecture)
case "$ARCH" in
  amd64) KIND_ARCH=amd64 ;;
  arm64) KIND_ARCH=arm64 ;;
  *) echo "Unsupported architecture: $ARCH"; exit 1 ;;
esac
curl -Lo ./kind "https://kind.sigs.k8s.io/dl/v0.33.0/kind-linux-${KIND_ARCH}"
chmod +x ./kind
sudo mv ./kind /usr/local/bin/kind
kind version
```

## 5. Get this repository
```bash
git clone https://github.com/YOUR_GITHUB_USERNAME/cloudnotes-k8s.git
cd cloudnotes-k8s
```
Or upload/unzip the project archive if you have not pushed it to GitHub yet.

## 6. Create the kind cluster
```bash
kind create cluster --name cloudnotes --config kind-config.yaml
kubectl cluster-info --context kind-cloudnotes
kubectl get nodes
```
The kind node is a Docker container. `extraPortMappings` maps EC2 host port 8080 to port 30080 on that node. The Kubernetes NodePort Service listens on 30080.

## 7. Build and load the application image
```bash
docker build -t cloudnotes:1.0 .
kind load docker-image cloudnotes:1.0 --name cloudnotes
docker images | grep cloudnotes
```
`kind load` is important: the Kubernetes node container has its own image cache. Building the image on EC2 alone does not automatically make it available inside kind.

## 8. Set a database password and deploy
Edit `k8s/postgres-secret.yaml` and replace `CHANGE_ME_BEFORE_DEPLOY` with a long unique password. Do not commit a real password to a public Git repository.
```bash
kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/postgres-secret.yaml
kubectl apply -f k8s/postgres-pvc.yaml
kubectl apply -f k8s/postgres.yaml
kubectl apply -f k8s/app-configmap.yaml
kubectl apply -f k8s/app-deployment.yaml
```
Wait for PostgreSQL and app:
```bash
kubectl get pods -n cloudnotes -w
```
When pods are ready, press Ctrl+C. Check:
```bash
kubectl get all -n cloudnotes
kubectl get pvc -n cloudnotes
kubectl describe deployment cloudnotes -n cloudnotes
```

## 9. Open the app in your browser
Visit:
```text
http://EC2_PUBLIC_IP:8080
```
API docs:
```text
http://EC2_PUBLIC_IP:8080/docs
```
Use your EC2 public IPv4 address. If it does not load, verify the EC2 Security Group allows TCP 8080 from your current public IP and check:
```bash
docker ps
kubectl get pods -n cloudnotes
kubectl get svc -n cloudnotes
kubectl logs deployment/cloudnotes -n cloudnotes
kubectl logs deployment/postgres -n cloudnotes
curl -i http://localhost:8080/health
```

## 10. Practice Kubernetes operations
```bash
kubectl get pods -n cloudnotes -o wide
kubectl describe pod -n cloudnotes
kubectl logs deployment/cloudnotes -n cloudnotes
kubectl scale deployment cloudnotes --replicas=3 -n cloudnotes
kubectl get pods -n cloudnotes
kubectl rollout status deployment/cloudnotes -n cloudnotes
kubectl rollout history deployment/cloudnotes -n cloudnotes
kubectl get events -n cloudnotes --sort-by=.metadata.creationTimestamp
```
Note: scaling the API is safe for this stateless demo. Do not scale the single PostgreSQL Deployment to multiple replicas; that requires database replication design.

## 11. Update the application
After changing source code:
```bash
docker build -t cloudnotes:1.1 .
kind load docker-image cloudnotes:1.1 --name cloudnotes
```
Change `image: cloudnotes:1.0` to `image: cloudnotes:1.1` in `k8s/app-deployment.yaml`, then:
```bash
kubectl apply -f k8s/app-deployment.yaml
kubectl rollout status deployment/cloudnotes -n cloudnotes
```

## 12. Push the project to GitHub
Create an empty public repository named `cloudnotes-k8s` on GitHub. From the project directory:
```bash
git init
git add .
git commit -m "Initial CloudNotes Kubernetes deployment"
git branch -M main
git remote add origin https://github.com/YOUR_GITHUB_USERNAME/cloudnotes-k8s.git
git push -u origin main
```
Before pushing, check that no real passwords, private keys, `.pem` files or `.env` files are present.

## Troubleshooting
- **ImagePullBackOff:** run `kind load docker-image cloudnotes:1.0 --name cloudnotes`; verify the image name/tag matches the manifest.
- **CrashLoopBackOff:** inspect `kubectl logs` and `kubectl describe pod`.
- **App not ready:** inspect PostgreSQL pod, Secret keys, and `kubectl logs deployment/cloudnotes -n cloudnotes`.
- **Website timeout:** verify EC2 security group TCP 8080 and `docker ps` shows the kind node; check `curl localhost:8080`.
- **PVC Pending:** inspect `kubectl get storageclass` and `kubectl describe pvc postgres-pvc -n cloudnotes`.

## Cleanup
```bash
kubectl delete namespace cloudnotes
kind delete cluster --name cloudnotes
```
Deleting the cluster deletes its local cluster storage. Export/back up any notes you want to keep first.
