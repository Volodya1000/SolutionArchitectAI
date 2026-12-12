#!/usr/bin/env bash
# Supported entry point: Debian 13, Docker Engine + Compose v2, curl, iproute2.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
set +x
umask 077
project="${SAA_COMPOSE_PROJECT:-solution-architect-ai}"
config='.env'
config_temporary=''
trap '[[ -z "$config_temporary" ]] || rm -f -- "$config_temporary"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
action="${1:-start}"
fail() { printf '%s\n' "$*" >&2; exit 1; }
[[ "$project" =~ ^[a-z0-9][a-z0-9_-]*$ ]] || fail 'Некорректное имя установки.'
# Reuse the existing Cloud adapter when this managed environment supplies a proxy CA.
if [[ "${SAA_CLOUD_LAUNCHER_READY:-}" != 1 ]] && {
  [[ "${SAA_CLOUD_TRANSPORT:-}" == 1 ]] ||
  { [[ -r /etc/codex/network-policy.json && -n "${HTTP_PROXY:-${http_proxy:-}}" && -n "${HTTPS_PROXY:-${https_proxy:-}}" ]] && command -v uv >/dev/null; };
}; then
  command -v uv >/dev/null || fail 'Для Cloud-транспорта нужен предустановленный uv; обычный Debian-запуск использует только Docker.'
  exec uv run --locked --project backend python -m tools.cloud_compose --transport --launcher "$action"
fi
command -v docker >/dev/null || fail 'Docker не найден. Установите Docker Engine и Compose v2.'
docker info >/dev/null 2>&1 || fail 'Docker недоступен. Запустите Docker и проверьте права доступа к его сокету.'
docker compose version >/dev/null 2>&1 || fail 'Нужен Docker Compose v2.'
compose() { docker compose --project-name "$project" --env-file "$config" "$@"; }
validate_profile() {
  local resolved variable value endpoint='' model='' key='' mode=''
  # Compose resolves quoting and interpolation. Never source dotenv or print its values.
  resolved="$(compose config --environment 2>/dev/null)" || fail 'Не удалось прочитать профиль модели. Проверьте .env или выполните bash start.sh configure.'
  while IFS='=' read -r variable value; do
    case "$variable" in
      SAA_LLM__BASE_URL) endpoint="$value" ;;
      SAA_LLM__MODEL) model="$value" ;;
      SAA_LLM__API_KEY) key="$value" ;;
      SAA_LLM__CONNECTION_MODE) mode="$value" ;;
    esac
  done <<< "$resolved"
  [[ "$endpoint" =~ ^https?://[a-zA-Z0-9.:_-]+(/[a-zA-Z0-9._/-]*)?$ && "$model" =~ ^[a-zA-Z0-9._:/-]+$ ]] || fail 'Неполный или некорректный профиль: нужны SAA_LLM__BASE_URL и SAA_LLM__MODEL без секретов в URL. Выполните bash start.sh configure.'
  case "$mode" in
    fake)
      [[ "$endpoint" == 'http://fake-llm:8000/v1' && "$model" == fake-chat ]] || fail 'Режим fake должен использовать тестовую модель fake-chat на fake-llm. Выполните bash start.sh configure.'
      ;;
    local|external)
      [[ "$endpoint" != *fake-llm* && "$model" != fake-chat ]] || fail 'Fake разрешён только при явном SAA_LLM__CONNECTION_MODE=fake. Выполните bash start.sh configure.'
      if [[ "$mode" == external ]]; then
        [[ -n "${key//[[:space:]]/}" && "$key" != local-no-external-key ]] || fail 'Для внешней модели нужен SAA_LLM__API_KEY. Выполните bash start.sh configure и введите ключ скрыто.'
      fi
      ;;
    *) fail 'Выберите SAA_LLM__CONNECTION_MODE: external, local или fake (только тест). Выполните bash start.sh configure.' ;;
  esac
}
configure() {
  local mode endpoint model key connection_mode structured_mode=''
  printf 'Режим: 1 — внешняя модель, 2 — локальная, 3 — fake (только демонстрация)\n'
  read -r -p 'Выберите 1, 2 или 3: ' mode
  if [[ "$mode" == 3 ]]; then
    endpoint='http://fake-llm:8000/v1'; model='fake-chat'; key='local-no-external-key'; connection_mode='fake'
  else
    if [[ "$mode" == 1 ]]; then connection_mode=external; else connection_mode=local; fi
    [[ "$mode" == 1 || "$mode" == 2 ]] || fail 'Выберите режим 1, 2 или 3.'
    read -r -p 'OpenAI-compatible URL с /v1 (без ключа): ' endpoint
    [[ "$endpoint" =~ ^https?://[a-zA-Z0-9.:_-]+(/[a-zA-Z0-9._/-]*)?$ ]] || fail 'Нужен HTTP(S) URL без ключа, query, пробелов и userinfo.'
    [[ "$endpoint" != *fake-llm* ]] || fail 'Для fake выберите режим 3.'
    read -r -p 'Имя модели: ' model
    [[ "$model" =~ ^[a-zA-Z0-9._:/-]+$ ]] || fail 'Некорректное имя модели.'
    read -r -s -p 'API-ключ (скрыт; для локальной можно Enter): ' key
    printf '\n'
    [[ "$key" != *"'"* && "$key" != *$'\r'* ]] || fail 'Недопустимый символ в ключе.'
    [[ -n "$key" || "$mode" == 2 ]] || fail 'Для внешней модели нужен API-ключ.'
    key="${key:-local-no-external-key}"
  fi
  if [[ "${endpoint%/}" == 'https://generativelanguage.googleapis.com/v1beta/openai' ]]; then
    structured_mode=json_text
  fi
  [[ ! -L "$config" ]] || fail 'Файл настроек не должен быть символьной ссылкой.'
  local temporary
  temporary="$(mktemp "${config}.XXXXXX")"
  config_temporary="$temporary"
  if [[ -f "$config" ]]; then
    if [[ -n "$structured_mode" ]]; then
      sed '/^SAA_LLM__\(BASE_URL\|MODEL\|API_KEY\|CONNECTION_MODE\|STRUCTURED_MODE\)=/d' "$config" > "$temporary"
    else
      sed '/^SAA_LLM__\(BASE_URL\|MODEL\|API_KEY\|CONNECTION_MODE\)=/d' "$config" > "$temporary"
    fi
  fi
  printf "SAA_LLM__BASE_URL='%s'\nSAA_LLM__MODEL='%s'\nSAA_LLM__API_KEY='%s'\nSAA_LLM__CONNECTION_MODE='%s'\n" "$endpoint" "$model" "$key" "$connection_mode" >> "$temporary"
  if [[ -n "$structured_mode" ]]; then
    printf 'SAA_LLM__STRUCTURED_MODE=%s\n' "$structured_mode" >> "$temporary"
  fi
  chmod 600 "$temporary"
  mv -- "$temporary" "$config"
  config_temporary=""
  printf 'Настройки сохранены приватно. Запустите ./start.sh. Запросы к модели ещё не выполнялись.\n'
}
if [[ "$action" == configure ]]; then configure; exit; fi
if [[ ! -f "$config" ]]; then
  [[ -t 0 ]] || fail 'Нет настроек. Выполните ./start.sh configure в терминале.'
  configure
fi
# Compose inherits environment ahead of dotenv. Explicit settings must win over an old shell profile.
while IFS='=' read -r variable _; do
  [[ "$variable" == SAA_LLM__* ]] && unset "$variable"
done < <(env)
# Read only the four numeric port keys; never source or evaluate the dotenv file.
while IFS='=' read -r variable value; do
  case "$variable" in
    COMPOSE_FRONTEND_PORT|COMPOSE_BACKEND_PORT|COMPOSE_POSTGRES_PORT|COMPOSE_FAKE_LLM_PORT)
      value="${value//\'/}"; value="${value//\"/}"
      [[ "$value" =~ ^[0-9]+$ ]] || fail 'Некорректный порт в .env.'
      [[ -v "$variable" ]] || export "$variable=$value"
      ;;
  esac
done < "$config"
export COMPOSE_BIND_HOST=127.0.0.1
export COMPOSE_FRONTEND_PORT="${COMPOSE_FRONTEND_PORT:-3000}"
export COMPOSE_BACKEND_PORT="${COMPOSE_BACKEND_PORT:-18000}"
export COMPOSE_POSTGRES_PORT="${COMPOSE_POSTGRES_PORT:-15433}"
export COMPOSE_FAKE_LLM_PORT="${COMPOSE_FAKE_LLM_PORT:-18001}"
case "$action" in
  stop)
    compose stop
    printf 'Остановлено. Все volumes сохранены. Повторный запуск: ./start.sh\n'
    ;;
  status) compose ps ;;
  start|update)
    validate_profile
    command -v curl >/dev/null || fail 'Нужен curl (пакет Debian curl).'
    command -v ss >/dev/null || fail 'Нужен ss (пакет Debian iproute2).'
    started=$SECONDS
    for pair in "frontend:$COMPOSE_FRONTEND_PORT" "backend:$COMPOSE_BACKEND_PORT" "postgres:$COMPOSE_POSTGRES_PORT" "fake-llm:$COMPOSE_FAKE_LLM_PORT"; do
      service="${pair%%:*}"; port="${pair##*:}"
      [[ "$port" =~ ^[0-9]+$ && "$port" -gt 1024 && "$port" -lt 65536 ]] || fail 'Порт должен быть числом от 1025 до 65535.'
      if [[ -n "$(ss -H -ltn "sport = :$port")" && -z "$(compose ps --status running -q "$service")" ]]; then
        fail "Порт $port занят. Освободите его или задайте соответствующий COMPOSE_FRONTEND_PORT, COMPOSE_BACKEND_PORT, COMPOSE_POSTGRES_PORT или COMPOSE_FAKE_LLM_PORT в .env и повторите запуск. Данные не изменены."
      fi
    done
    build_flag=--build
    if [[ "$action" == start ]] && docker image inspect "${QUALITY_IMAGE_PREFIX:-$project}-backend" "${QUALITY_IMAGE_PREFIX:-$project}-frontend" "${QUALITY_IMAGE_PREFIX:-$project}-fake-llm" >/dev/null 2>&1; then
      build_flag=--no-build
    fi
    printf 'Запуск. Первая сборка может занять несколько минут…\n'
    if ! compose up -d "$build_flag" --wait --wait-timeout 240; then
      fail "Запуск не завершён. Проверьте Docker, доступ к registry, свободное место и порты. Данные сохранены. Повторите ./start.sh $action; состояние: ./start.sh status. При ошибке миграции сохраните volumes и обратитесь к сопровождению; не выполняйте down -v."
    fi
    address="http://127.0.0.1:$COMPOSE_FRONTEND_PORT"
    curl --noproxy '*' -fsS --max-time 10 "$address/api/health/ready" >/dev/null || fail 'API недоступен. Выполните ./start.sh status.'
    curl --noproxy '*' -fsS --max-time 10 "$address/" >/dev/null || fail 'Интерфейс недоступен. Выполните ./start.sh status.'
    projects="$(curl --noproxy '*' -fsS --max-time 15 "$address/api/projects")"
    [[ "$projects" == *'"can_create_tasks":true'* ]] || fail 'Подготовка проекта не завершена. Откройте меню проекта в приложении: там указаны причина и восстановление. Не удаляйте volumes.'
    printf 'Готово за %s с: %s\nОткройте меню проекта → Новая задача → Документы → загрузите BRD.\nВ индикаторе модели проверьте режим и нажмите «Проверить подключение».\nОстановка: ./start.sh stop. Данные в volumes %s_{postgres-data,git-data,file-data}.\n' "$((SECONDS-started))" "$address" "$project"
    ;;
  *) fail 'Использование: ./start.sh [start|stop|status|configure|update]' ;;
esac
