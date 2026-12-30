# Week 10: Ship it (Docker, AWS and CI/CD)

Part of the **AI Engineer** series. For nine weeks the agent has only run on your laptop. This week we package it so it runs the same everywhere, make GitHub test it on every change, and set up a deploy to AWS that only happens when the tests pass and a person says yes.

Watch the video: `https://youtu.be/VHpyNOh6Ypc`

## The one idea

**Nothing reaches production unless a machine checked it first.** Every push runs the Week 8 evals. If the pass rate drops, or a case that used to pass now fails, the build goes red and nothing ships.

```
git push
   |
   test      run_evals.py --baseline baseline.json --min-pass 0.9      (fails the build if worse)
   |
   docker    build the image, start it, check /ready, /health, and that no key = 401
   |
   deploy    main only, after a person approves: push to ECR, roll the ECS service
```

## What you build

| Piece | What it does |
|---|---|
| `config.py` | `settings_problems`: the service refuses to start in prod with a missing or unsafe setting |
| `main.py` | a `/ready` route: "can this copy do real work?" (the database answers). `/health` stays "the process is up" |
| `Dockerfile` | the image: slim Python, a normal user, libraries first, a health check, no secrets |
| `.dockerignore` and `docker-compose.yml` | keep secrets out of the image, and run it locally with one command |
| `.github/workflows/ci.yml` | test, docker smoke test, and a gated deploy |

## Setup

You need Python 3.10 or newer. Docker is optional for the checker, but you need it to build the image.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r start/requirements-dev.txt
```

## Folders

- `start/` has TODOs 1 to 6. This is where you work. Everything from Weeks 1 to 9 is provided. `start/` is a complete app folder: when you put it on GitHub, **`start/` becomes the repo root** (so `.github/workflows` sits at the top of your repo).
- `finished/` is the finished version. Peek if you get stuck.
- `check.py` tests your code. It needs no key, no server, no Docker and no internet.

## Work through it

```bash
python check.py start
```

| TODO | File | What |
|---|---|---|
| 1 | `config.py` | `settings_problems`: the rules for dev and prod |
| 2 | `main.py` | `/ready` asks the database, and answers 503 if it cannot |
| 3 | `Dockerfile` | write it, in the order the comments give |
| 4 | `.dockerignore`, `docker-compose.yml` | keep secrets out, run it with one command |
| 5 | `.github/workflows/ci.yml` | the evals step and the docker job |
| 6 | `.github/workflows/ci.yml` | the deploy job |

The untouched `start/` passes 157 of 190 checks. After each TODO you should see about 166, 167, 176, 182, 184 and 190. `finished/` passes all 190.

## Try it

Without Docker:

```bash
cd start        # or finished
STAFF_API_KEY=pick-a-long-secret FAKE_LLM=1 python -m uvicorn main:app --port 8001
```

With Docker (needs Docker Desktop or Docker Engine running):

```bash
cd start        # or finished
STAFF_API_KEY=pick-a-long-secret-value FAKE_LLM=1 APP_ENV=dev docker compose up --build
curl localhost:8000/ready
curl -H "X-API-Key: demo-key-001" localhost:8000/orders/ORD-1001
```

On Windows PowerShell, set the variables first: `$env:STAFF_API_KEY="pick-a-long-secret-value"`.

See the prod rules work: run the image with `APP_ENV=prod` and a short staff key. It stops at once and tells you why.

```bash
docker run --rm -e APP_ENV=prod -e STAFF_API_KEY=short agent:local
```

(Build it first: `docker build -t agent:local .`)

## Deploy to AWS (the once-only setup)

> **Honest note:** I could not run Docker or an AWS account where I built this repo. The Python, the settings rules and the structure of every file are tested by `check.py`. The `docker build`, the container itself and the AWS commands below are written from the AWS documentation and **have not been run by me**. Run them once yourself, and fix what your account needs, before you rely on them.

We use **Amazon ECS Express Mode**: you give it an image and two roles, and it creates the load balancer, HTTPS, scaling and logs for you. (AWS App Runner would be the obvious choice, but it has been closed to new customers since April 30, 2026.)

1. **Roles.** Create the task execution role and the infrastructure role (AWS getting-started page for Express Mode, step 1). The infrastructure role uses the managed policy `AmazonECSInfrastructureRoleforExpressGatewayServices`.
2. **Repository.** Create an ECR repository for the image.
3. **First deploy, by hand.** Push an image, then create the service once:

```bash
aws ecs create-express-gateway-service \
  --service-name ai-agent \
  --execution-role-arn  arn:aws:iam::ACCOUNT:role/ecsTaskExecutionRole \
  --infrastructure-role-arn arn:aws:iam::ACCOUNT:role/ecsInfrastructureRoleForExpressServices \
  --primary-container '{"image":"ACCOUNT.dkr.ecr.REGION.amazonaws.com/ai-agent:FIRST_TAG","containerPort":8000,"environment":[{"name":"APP_ENV","value":"prod"},{"name":"DB_PATH","value":"/data/agent.db"}],"secrets":[{"name":"STAFF_API_KEY","valueFrom":"arn:aws:secretsmanager:REGION:ACCOUNT:secret:ai-agent-staff-key"},{"name":"ANTHROPIC_API_KEY","valueFrom":"arn:aws:secretsmanager:REGION:ACCOUNT:secret:ai-agent-anthropic-key"}]}' \
  --health-check-path /ready \
  --monitor-resources
```

   The secrets come from AWS Secrets Manager, never from the image or the repo. The execution role needs permission to read them. Note the service ARN it prints.
4. **GitHub to AWS without keys (OIDC).** In IAM, add GitHub as an identity provider and create a deploy role that GitHub's workflow can assume. Allow only your repo and the `main` branch. It needs to push to ECR and call `ecs:UpdateExpressGatewayService`.
5. **GitHub settings.** Repo variables: `AWS_REGION`, `ECR_REPOSITORY`, `AWS_DEPLOY_ROLE_ARN`, `ECS_SERVICE_ARN`. Create an environment called `production` and add yourself as a required reviewer. That is the approval button.

> **Check before you rely on it:** the deploy job runs `aws ecs update-express-gateway-service --primary-container '{"image": ...}'`. The AWS pages I found list the container fields (`image`, `containerPort`, `environment`, `secrets`) but I did not find a worked example that sends only the image. Run it once by hand and confirm your port, environment values and secrets are still set afterwards. If an update replaces the whole container block, put the full JSON in the workflow instead.

## What this does, and does not, give you

1. **Same everywhere.** The image holds the code and the libraries. What changes between laptop, CI and AWS is only the environment variables.
2. **Secrets stay out of the image.** They arrive as environment variables when the container starts. `.dockerignore` keeps `.env` and `*.db` out.
3. **Fails early.** A missing staff key stops the new version at startup, so the old one keeps running.
4. **No stored AWS keys.** GitHub proves who it is with OIDC and gets temporary credentials.
5. **A person approves.** The deploy waits on the `production` environment.

## Not built yet (on purpose)

- **A real database.** SQLite is a file inside the container. On ECS without extra storage it disappears when the task restarts, and two copies would not share it. The compose file keeps it on a volume, which is fine on a laptop. A real deployment needs a managed database (for example Amazon RDS) or shared storage. We keep SQLite so the series stays simple. Do not put real customers on it.
- **One worker.** uvicorn runs one process. Run more copies for more traffic, which needs the shared database above.
- **Pinned libraries.** `requirements.txt` uses `>=`, so two builds on different days can install different versions. A real project pins exact versions (a lock file).
- **Monitoring and cost limits.** Week 11.
- **Rollback.** Redeploy an older image tag. Express Mode also has alarm-based rollback options, which we do not set up.

## Next: Week 11

Monitoring and cost: logs, traces, token spend, and rate limits so one customer cannot run up the bill.
