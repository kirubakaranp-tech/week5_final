# Deployment Runbook - HR Assistant on AWS EC2

This runbook takes the code from `git push` to a live URL: `http://<ec2-public-ip>:8000`.
Follow the steps in order. Commands in **PowerShell** run on your Windows PC; commands in
**server** run in the ssh window on EC2.

## 1. Prerequisites

- An AWS account (region **Asia Pacific (Mumbai) ap-south-1**)
- Git and OpenSSH on your PC (both come with Windows 10/11 and Git for Windows)
- Push access to `https://github.com/kirubakaranp-tech/week5_final` (branch `feature/production`)
- If the repo is private: a GitHub personal access token with the **repo** scope
- A Groq API key
- Your PC's public IPv4 address: open https://checkip.amazonaws.com (example: `223.239.62.213`)

## 2. Environment variables

The server needs a `.env` file in the project folder. It is never committed to git.

| Variable | Example | What it is |
|---|---|---|
| `SECRET_KEY` | output of `openssl rand -hex 32` | Signs the JWT login tokens |
| `POSTGRES_PASSWORD` | a new strong password | Admin password of PostgreSQL in Docker |
| `READONLY_DB_PASSWORD` | another new password | Password of the read-only user the app uses |
| `OPENAI_API_KEY` | `gsk_...` | Groq API key |
| `OPENAI_BASE_URL` | `https://api.groq.com/openai/v1` | Groq address |
| `OPENAI_MODEL` | `openai/gpt-oss-120b` | Model for routing and answers |

Use new values on the server, not the ones from your laptop.

## 3. Push the code (PowerShell)

```
cd B:\week5_final
git checkout feature/production
git add .
git commit -m "Describe the change"
git push
git tag v1.0
git push origin v1.0
```

Give every version that you deploy a tag (`v1.0`, `v1.1`, ...). The rollback in step 9 uses the tags.

## 4. Create the server (AWS console, one time)

1. **EC2 → Launch instance**.
2. Name `hr-assistant`. Image **Ubuntu Server 24.04 LTS**, 64-bit (x86).
3. Instance type **t3.small** (2 GB, free tier eligible). Do not use t3.micro: the build runs out of memory.
4. Key pair: **Create new key pair**, RSA, `.pem`. Save it as `B:\keys\hr-key.pem`.
5. Network settings → **Edit** → create a security group with only these 2 rules:

   | Type | Port | Source |
   |---|---|---|
   | SSH | 22 | Custom `<your-ipv4>/32` |
   | Custom TCP | 8000 | Custom `<your-ipv4>/32` |

   Do not use "My IP" if it shows an address with colons (`2401:...`). That is IPv6 and will not work.
   Type your IPv4 address by hand. Never open 5432, 6333 or 6379: the database, Qdrant and Redis stay
   inside the Docker network.
6. Storage **30 GiB gp3** → **Launch instance**.
7. **Instances** → tick the instance → copy the **Public IPv4 address**. This is `<ec2-ip>` below.

## 5. Allow the server to send logs to CloudWatch (AWS console, one time)

1. **IAM → Roles → Create role** → Trusted entity **AWS service**, use case **EC2** → Next.
2. Tick the policy **CloudWatchAgentServerPolicy** → Next → Role name `hr-assistant-logs` → **Create role**.
3. **EC2 → Instances** → tick the instance → **Actions → Security → Modify IAM role** →
   choose `hr-assistant-logs` → **Update IAM role**.

## 6. Set up the server (one time)

Connect (PowerShell):

```
icacls B:\keys\hr-key.pem /inheritance:r /grant:r "$($env:USERNAME):R"
icacls B:\keys\hr-key.pem /remove "NT AUTHORITY\Authenticated Users" "BUILTIN\Users" "Everyone"
ssh -i B:\keys\hr-key.pem ubuntu@<ec2-ip>
```

Answer `yes` the first time. The prompt changes to `ubuntu@ip-...:~$`.

Install Docker (server):

```
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu
exit
```

Connect again with the same `ssh` command, then (server):

```
docker run hello-world
sudo fallocate -l 4G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
free -h
```

`free -h` must show `Swap: 4.0Gi`. The swap gives the 2 GB server enough memory for the AI models.

Get the code and create `.env` (server):

```
git clone -b feature/production https://github.com/kirubakaranp-tech/week5_final.git
cd week5_final
openssl rand -hex 32
nano .env
chmod 600 .env
```

In nano, type the 6 lines from step 2. Save with **Ctrl+O**, **Enter**, close with **Ctrl+X**.
The `.env` lines go into the file, not into the terminal.

## 7. Deploy (server)

Quick way: `bash deploy.sh` does steps 6 and 7 for you (see `docs/cold_start.md`). By hand:

```
cd ~/week5_final
docker compose -f docker-compose.yml -f docker-compose.aws.yml up -d --build
docker compose ps -a
```

The first build takes 10-15 minutes. Run `docker compose ps -a` until you see:

| Service | Status |
|---|---|
| setup | Exited (0) - the HR database and the documents are loaded |
| api | Up (healthy) |
| db | Up (healthy) |
| worker, qdrant, redis | Up |

If it fails with `NoCredentialProviders` or `failed to initialize logging driver`, the IAM role from
step 5 is not attached to the instance.

To deploy a new version later (server):

```
cd ~/week5_final
git fetch --tags
git checkout v1.1
docker compose -f docker-compose.yml -f docker-compose.aws.yml up -d --build
```

## 8. Smoke tests

1. On the server: `curl http://localhost:8000/health`
2. In the browser on your PC: `http://<ec2-ip>:8000/health`

   Expected: `{"status":"ok","db":"ok","llm":"ok","qdrant":"ok","redis":"ok"}`
3. Real questions (PowerShell):

   ```
   cd B:\week5_final
   .venv\Scripts\activate
   $env:API_URL="http://<ec2-ip>:8000"
   python -m evaluation.smoke_test
   ```

   Expected: 5 questions, each with `Status: 200`, an answer and its sources.

`localhost` always means the machine where you type the command. On your PC it is your PC, not the server.

## 9. Rollback

If the new version fails the smoke tests, go back to the last good tag (server):

```
cd ~/week5_final
git tag
git checkout v1.0
docker compose -f docker-compose.yml -f docker-compose.aws.yml up -d --build
docker compose ps -a
```

Then run the smoke tests (step 8) again. The data in the volumes (`postgres_data`, `qdrant_data`) is kept.
`.env` is not in git, so it does not change. Never run `docker compose down -v` during a rollback:
`-v` deletes the database and the vectors.

## 10. Read the logs

**CloudWatch (AWS console):**

1. **CloudWatch → Logs → Log groups → hr-assistant**.
2. Each container has its own log stream, for example `week5_final-api-1`.
3. Open a stream to read it, or use **Logs Insights** on `hr-assistant` with:

   ```
   fields @timestamp, @message
   | filter @logStream like /api/ and @message like /"status": 5/
   | sort @timestamp desc
   ```

   This shows API requests that ended with a 5xx error. Each API line is JSON with `request_id`,
   `user_id`, `role`, `path`, `status` and `duration_ms`.

**On the server:**

```
docker compose logs api --tail 50
docker compose logs -f worker
docker compose logs setup
```

## 11. Stop the server

**EC2 → Instances → tick the instance → Instance state → Stop instance**. The containers start again by
themselves when the instance starts. A stopped instance gets a **new public IP** when it starts again.
**Terminate** deletes the server and its disk.

## 12. Troubleshooting

| # | Problem | Cause | Fix |
|---|---|---|---|
| 1 | `ssh` or the browser says "timed out" | Port not open, or your home IP changed | Check https://checkip.amazonaws.com. EC2 → Security groups → Edit inbound rules: SSH 22 and Custom TCP 8000 with `<new-ip>/32`. Use `http://` (not https) and `:8000` |
| 2 | `ssh`: "UNPROTECTED PRIVATE KEY FILE" / "bad permissions" | Windows lets other users read the `.pem` file | Run the 2 `icacls` commands in step 6 again |
| 3 | `db` exits, or `WARN The "POSTGRES_PASSWORD" variable is not set` | `.env` missing, not saved, or the lines were typed into the terminal | `cat .env` must show the 6 names. Fix with `nano .env`, then `docker compose down -v` (first start only) and deploy again |
| 4 | `/health` shows `"llm":"down"` | Wrong or expired Groq key | `nano .env`, fix `OPENAI_API_KEY`, then `docker compose -f docker-compose.yml -f docker-compose.aws.yml up -d` |
| 5 | Build stops with `Killed`, or `setup` shows `Exited (1)` | Out of memory (no swap) or a failed load | `free -h` must show 4 GB swap (step 6). Read `docker compose logs setup` and fix the error shown |
