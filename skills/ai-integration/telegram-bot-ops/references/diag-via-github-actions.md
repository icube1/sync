# Диагностика/деплой VPS, когда SSH из РФ забанен

Если прямой ssh с ПК даёт timeout, а GitHub у репозитория есть (например `icube1/analytics`, публичный):
атаки на сервер делаем из GitHub Actions — раннеры заграничные, `secrets.DEPLOY_HOST/DEPLOY_USER/DEPLOY_SSH_KEY` уже настроены.

## Одноразовый диагностический прогон
1. От ветки master создать ветку `diag/<name>`, добавить workflow с триггером `on: push: branches: [diag/<name>]`.
2. В шаге: записать ключ из `secrets.DEPLOY_SSH_KEY` в `~/.ssh/id`, затем
   `ssh -o StrictHostKeyChecking=no -i ~/.ssh/id "$SSH_USER@$SSH_HOST" 'bash -s' <<'REMOTE' > report.txt 2>&1 ... REMOTE`.
3. `permissions: contents: write`, затем `git add report.txt && git commit && git push` — отчёт вернётся в ветку.
4. Локально: `git fetch origin diag/<name> && git show origin/diag/<name>:report.txt`.
5. После — удалить ветку локально и на origin (`git push origin --delete ...`).

## Pitfalls
- YAML: все строки heredoc должны иметь одинаковый отступ, иначе «Invalid workflow file» и мгновенный failure (вложенный python -c — в одну строку).
- Мониторинг runs без gh: `curl -s https://api.github.com/repos/<owner>/<repo>/actions/runs?branch=<b>` (для публичного репо токен не нужен; push токен лежит в git credential manager: `printf 'protocol=https\nhost=github.com\n\n' | git credential fill`).
- Данные бэкапа: архив на сервере в `/root/analytics-data-<date>.tgz`.

## Что на проде (16.12.2026)
- Сайт gala-soft.ru обслуживает Next.js `analytics.service` (`/opt/analytics`, порт 3000, данные `/opt/analytics/data` + `/opt/analytics/statements`).
- `/opt/analytics-platform` (Rust finance-api) — staging, `finance-api` висит в `activating`; job `platform-stage` в Deploy падает по этой причине (старая проблема, деплой `deploy` при этом зелёный).
- `taxProfile` в `/opt/analytics/data/portfolios/default.json` отсутствовал — жил только в localStorage браузера.
