.PHONY: up down logs test

up:
	docker-compose up -d --build

down:
	docker-compose down -v

logs:
	docker-compose logs -f api

test:
	@echo "Running tests..."
	@python3 tests/test_webhook.py
	@python3 tests/test_messages.py
	@python3 tests/test_stats.py
