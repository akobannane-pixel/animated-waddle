#!/bin/bash

# Update system
sudo apt update && sudo apt upgrade -y

# Install Docker
sudo apt install -y apt-transport-https ca-certificates curl software-properties-common
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /usr/share/keyrings/docker-archive-keyring.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/docker-archive-keyring.gpg] https://download.docker.com/linux/ubuntu $(lsb_release -cs) stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin

# Enable Docker service
sudo systemctl enable docker
sudo systemctl start docker

# Add user to docker group
sudo usermod -aG docker ubuntu

# Clone repo (assuming git is installed)
git clone https://github.com/your-repo/menon_vpn_bot.git
cd menon_vpn_bot

# Copy .env (you need to upload it separately)
# cp .env.example .env

# Build and run
docker-compose up -d

# Install Xray (assuming you have the binary)
# wget https://github.com/XTLS/Xray-core/releases/download/v1.8.4/Xray-linux-64.zip
# unzip Xray-linux-64.zip
# sudo mv xray /usr/local/bin/
# sudo chmod +x /usr/local/bin/xray

echo "Deployment complete. Check logs with docker-compose logs"