# Cold-start under 10 minutes

Goal: from a brand-new EC2 server to a working `/health` in less than 10 minutes.

## What was slow and what I changed

| Step | Before | Change | Why it is faster |
|---|---|---|---|
| Build the image on the server | 525 s (8 min 45 s) on t3.small | GitHub Actions builds the image on every push and stores it in GitHub's registry (`ghcr.io/kirubakaranp-tech/hr-assistant`) | The server only downloads the ready image. Torch and the 2 AI models are already inside it (pre-baked) |
| Image size | ragas and pytest inside | Moved to `requirements-dev.txt` | They are only needed for evaluation and tests, not to answer questions |
| Rebuilds in GitHub Actions | everything again | `cache-from: type=gha` | Layers that did not change are reused (layer caching) |
| Manual setup commands | about 15 commands typed by hand | `deploy.sh` | One command, no typing mistakes, timing printed at the end |

## One-time setup

1. Push to `feature/production`. Open the repo → **Actions** → wait for **Docker image** to be green.
2. GitHub → your profile → **Packages** → **hr-assistant** → **Package settings** → **Change visibility** →
   **Public**. The image has no secrets (`.env` is in `.dockerignore`), so the server can pull it without a login.
3. Billing alarm (once per AWS account):
   - **Billing and Cost Management → Billing preferences → Alert preferences → Edit** → tick
     **Receive CloudWatch billing alerts** → **Update**.
   - Switch the region (top right) to **US East (N. Virginia)**. Billing data only lives there.
   - **CloudWatch → Alarms → Create alarm → Select metric → Billing → Total Estimated Charge** → tick
     **USD** → **Select metric**.
   - Condition: **Greater than 1** (USD) → **Next**.
   - Notification: **Create new topic**, name `billing-alarm`, your email → **Create topic** → **Next**.
   - Name `billing-over-1-usd` → **Create alarm**. Click **Confirm subscription** in the email from AWS.

## Cold-start run

1. **EC2 → Launch instance**: Ubuntu 24.04, **t3.small**, key pair, security group `launch-wizard-1`
   (SSH 22 and 8000 from my IPv4 only), 30 GiB.
   **Advanced details → IAM instance profile → `hr-assistant-logs`** (CloudWatch logging). Write down the time.
2. When it is **Running**, connect: `ssh -i B:\keys\hr-key1.pem ubuntu@<new-ip>`
3. On the server, create `~/.env` with the 6 settings (`nano ~/.env`), then:

```
curl -fsSL https://raw.githubusercontent.com/kirubakaranp-tech/week5_final/feature/production/deploy.sh -o deploy.sh
bash deploy.sh
```

`deploy.sh` installs Docker, adds swap, clones the code, pulls the images, starts the stack with CloudWatch
logging, waits for `/health` and prints the timing. The timing is also saved in `~/deploy_timing.txt`.

4. From my PC: `http://<new-ip>:8000/health` and `python -m evaluation.smoke_test` (with `API_URL`).
5. **CloudWatch → Log groups → hr-assistant**: the new containers' log streams are there.

## Results

| Phase | Time |
|---|---|
| Launch click → server Running (EC2 console) | |
| Boot → script start (ssh, writing `.env`) | |
| Server ready (Docker + swap) | |
| Images ready (clone + pull) | |
| Stack healthy (setup + api) | |
| **Total cold-start (from boot)** | |

Old way (build on the server): about 13 min. New way: fill in from `~/deploy_timing.txt`.
