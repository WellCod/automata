bootstrap:
    bash scripts/bootstrap.sh

dev:
    docker compose -f docker-compose.yml -f docker-compose.dev.yml up

dev-whatsapp:
    WHATSAPP_API_URL=http://whatsapp-simulator:9020 docker compose -f docker-compose.yml -f docker-compose.dev.yml --profile simulator up

dev-web:
    pnpm --filter web dev

test:
    cd api && uv run pytest

lint:
    cd api && uv run ruff check . && uv run ruff format --check .
    cd web && pnpm lint

migrate:
    docker compose exec -T api alembic upgrade head

gen-api:
    node web/scripts/gen-api.mjs

seed set="minimal":
    docker exec \
      -e SEED_OWNER_EMAIL="${SEED_OWNER_EMAIL}" \
      -e SEED_OWNER_PASSWORD="${SEED_OWNER_PASSWORD}" \
      automata-api-1 python scripts/seed.py {{set}}

demo:
    docker compose -f docker-compose.demo.yml up -d

demo-reset:
    docker exec \
      -e SEED_OWNER_EMAIL="${SEED_OWNER_EMAIL}" \
      -e SEED_OWNER_PASSWORD="${SEED_OWNER_PASSWORD}" \
      automata-demo-api python scripts/demo_reset.py
