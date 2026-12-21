#!/bin/bash
set -e

REPO=https://github.com/kirubakaranp-tech/week5_final.git
BRANCH=feature/production
FOLDER=$HOME/week5_final
COMPOSE="sudo docker compose -f docker-compose.yml -f docker-compose.aws.yml"

show() {
    echo "$(( $1 / 60 )) min $(( $1 % 60 )) s"
}

if [ ! -f "$HOME/.env" ] && [ ! -f "$FOLDER/.env" ]; then
    echo "Create ~/.env first (the 6 settings in docs/runbook.md step 2)."
    exit 1
fi

boot=$(date -d "$(uptime -s)" +%s)
start=$(date +%s)

echo "== 1/3 Server setup"
if ! command -v docker > /dev/null; then
    curl -fsSL https://get.docker.com | sudo sh
    sudo usermod -aG docker "$USER"
fi
if ! swapon --show | grep -q swapfile; then
    sudo fallocate -l 4G /swapfile
    sudo chmod 600 /swapfile
    sudo mkswap /swapfile
    sudo swapon /swapfile
    echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
fi
server_ready=$(date +%s)

echo "== 2/3 Code and images"
if [ -d "$FOLDER" ]; then
    git -C "$FOLDER" pull
else
    git clone -b "$BRANCH" "$REPO" "$FOLDER"
fi
cd "$FOLDER"
if [ ! -f .env ]; then
    cp "$HOME/.env" .env
fi
chmod 600 .env
if ! $COMPOSE pull; then
    echo "Pull failed, building the image on this server instead (slow)."
    $COMPOSE build
fi
images_ready=$(date +%s)

echo "== 3/3 Start the stack"
$COMPOSE up -d --no-build
tries=0
until curl -sf http://localhost:8000/health > /dev/null; do
    tries=$((tries + 1))
    if [ $tries -gt 60 ]; then
        echo "The api is not healthy after 5 minutes."
        $COMPOSE ps -a
        $COMPOSE logs --tail 30 setup api
        exit 1
    fi
    sleep 5
done
healthy=$(date +%s)

curl -s http://localhost:8000/health
echo
{
    echo "Deploy on $(date)"
    echo "Boot to script start: $(show $((start - boot)))"
    echo "Server ready: $(show $((server_ready - start))) | Images ready: $(show $((images_ready - server_ready))) | Stack healthy: $(show $((healthy - images_ready)))"
    echo "Total deploy.sh: $(show $((healthy - start)))"
    echo "Total cold-start (from boot): $(show $((healthy - boot)))"
} | tee -a "$HOME/deploy_timing.txt"
