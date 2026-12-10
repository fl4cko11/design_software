# Отчет по лабораторной работе №4: перенос Docker Compose в Kubernetes

## Цель и исходный проект

В Kubernetes перенесен проект лабораторной №2: HTTP-приложение на Python,
обратный прокси Nginx и PostgreSQL. Приложение предоставляет `/health`, `/` и
`/notes`, позволяющий создавать и читать записи в БД.

Исходники приложения, Dockerfile и зависимости скопированы без изменений из
ветки `hw2`, коммит `954092c32292656f5af497f1fb2b6e726da7dee5`, в каталог
[`app/`](app/). Каталог `hw_4` содержит все необходимые файлы для сборки;
наличие `hw_2` в рабочей директории не требуется.

## Архитектура

```text
curl → localhost:8080 → kubectl port-forward → Service/nginx:80
     → Deployment/nginx → Service/app:8080 → Deployment/app
     → Service/db:5432 → StatefulSet/db → PVC/pgdata-db-0
```

Все ресурсы приложения находятся в namespace `hw4`.

| Docker Compose, лабораторная №2 | Kubernetes |
| --- | --- |
| Сервис `nginx` | Deployment и Service `nginx` |
| Сервис `app` | Deployment и Service `app` |
| Сервис `db` | StatefulSet и headless Service `db` |
| Том `pgdata` | PersistentVolumeClaim `pgdata-db-0`, 1 GiB |
| Обычные переменные окружения | ConfigMap `app-config` |
| Пароль из локального `.env` | Secret `database-credentials` |
| Конфигурация Nginx | ConfigMap `nginx-config`, смонтированный в контейнер |
| `depends_on` и healthcheck | Init-контейнер ожидания БД и startup/readiness/liveness probes |
| Доступ с хоста через Nginx | `port-forward` только к Service `nginx` |

Вместо Docker DNS используются имена Kubernetes Services. У приложения и БД
нет NodePort или LoadBalancer. Настройка отдельных сетей `frontend`/`backend`
из Compose заменена взаимодействием через Services; NetworkPolicy в этом стенде
не настраиваются. ClusterIP и headless Service не обеспечивают изоляцию Pod
друг от друга, но не публикуют их порты на хосте.

Приложение запускается с UID/GID `10001`, файловая система контейнера доступна
только для чтения, capabilities сброшены, повышение привилегий запрещено.
Для контейнеров заданы запросы и ограничения CPU и памяти. Проверка готовности
приложения выполняет `/health`, который обращается к PostgreSQL. Liveness
проверяет `/`, чтобы кратковременная недоступность БД не перезапускала HTTP-сервер.
Для Nginx предусмотрен отдельный эндпоинт liveness `/nginx-health`.

## Требования

- Запущенный Docker Engine или Docker Desktop.
- `kubectl` и `kind` в `PATH`, а также `openssl`.
- Интернет для загрузки образов и зависимости приложения.
- Linux amd64 или arm64 для сборки образа приложения.

В стенде используется kind v0.33.0 с Kubernetes v1.37.0. Установка kind описана
в [официальной инструкции](https://kind.sigs.k8s.io/docs/user/quick-start/#installation).
В macOS kind можно установить через `brew install kind`.
StorageClass `standard` создается kind автоматически. Для использования
манифестов в другом кластере требуется StorageClass по умолчанию с поддержкой PVC.
Локальный кластер состоит из одного узла с ограничением 2 CPU и 2 GiB памяти.
У каждого компонента приложения одна реплика.

## Сборка и развертывание

Все команды выполняются из `hw_4`.

```bash
./scripts/deploy.sh
```

Скрипт:

1. Создает локальный `.env` со случайным паролем, если файла еще нет.
2. Создает отдельный кластер kind `hw4` и ограничивает ресурсы узла.
3. Собирает `design-hw4-app:1.0` и загружает его в узел kind.
4. Применяет ресурсы через `kubectl apply -k`.
5. Ожидает готовности PostgreSQL, приложения и Nginx.

Конфигурация доступа к кластеру сохраняется в `.local/kubeconfig`. Скрипт
не изменяет контекст в пользовательском `~/.kube/config`. Настоящий `.env`
и `.local/` исключены из Git. `.env.example` содержит только шаблон.

Для последующих команд в текущем терминале:

```bash
export KUBECONFIG="$PWD/.local/kubeconfig"
kubectl cluster-info
kubectl -n hw4 get pods,services,pvc
```

Основные команды, выполняемые скриптом, при ручном запуске:

```bash
mkdir -p .local
export KUBECONFIG="$PWD/.local/kubeconfig"
(umask 077; printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 24)" > .env)
kind create cluster --name hw4 --config kind.yaml --kubeconfig "$KUBECONFIG" --wait 180s
docker update --cpus 2 --memory 2g --memory-swap 2g hw4-control-plane
docker build -t design-hw4-app:1.0 app/
kind load docker-image design-hw4-app:1.0 --name hw4
kubectl apply -k .
kubectl -n hw4 rollout status statefulset/db --timeout=300s
kubectl -n hw4 rollout status deployment/app --timeout=300s
kubectl -n hw4 rollout status deployment/nginx --timeout=180s
```

Ручная последовательность предназначена для первого запуска на чистом стенде.
Повторная генерация `.env` изменяет пароль только в Secret и не меняет пароль
в уже инициализированном PostgreSQL. Для работы с существующим PVC необходимо
сохранять исходный пароль.

## Проверка с хоста

В первом терминале:

```bash
export KUBECONFIG="$PWD/.local/kubeconfig"
kubectl -n hw4 port-forward service/nginx 8080:80 --address 127.0.0.1
```

Во втором терминале:

```bash
curl -i http://127.0.0.1:8080/health
curl -fsS http://127.0.0.1:8080/
```

Ожидаемый результат `/health`: HTTP 200 и
`{"status": "ok", "database": "ok"}`.

## Запрос curl внутри Kubernetes

Следующая команда создает временный Pod с curl, отправляет запрос к Nginx по
внутреннему DNS-имени и удаляет Pod после завершения:

```bash
kubectl -n hw4 run curl-check --image=curlimages/curl:8.16.0 \
  --restart=Never --rm -i --command -- \
  curl -fsSi http://nginx/health
```

Этот запрос проходит внутри кластера через Service `nginx`, приложение и БД.

## Создание записи и проверка постоянного хранилища

При работающем `port-forward`:

```bash
curl -i -X POST http://127.0.0.1:8080/notes \
  -H 'Content-Type: application/json' \
  -d '{"text":"Запись из Kubernetes"}'
curl -fsS http://127.0.0.1:8080/notes
```

POST возвращает HTTP 201 с идентификатором записи. Для проверки сохранности
данных пересоздается Pod PostgreSQL:

```bash
kubectl -n hw4 delete pod db-0
kubectl -n hw4 rollout status statefulset/db --timeout=180s
curl --retry 10 --retry-delay 2 --retry-all-errors -fsS \
  http://127.0.0.1:8080/notes
kubectl -n hw4 get pvc
```

StatefulSet создает новый Pod `db-0` и подключает прежний PVC. Ранее добавленная
запись должна остаться в ответе. PVC сохраняет данные при пересоздании Pod;
удаление всего кластера kind удаляет и его локальное хранилище.

## Диагностика

```bash
kubectl -n hw4 get pods -o wide
kubectl -n hw4 get events --sort-by=.lastTimestamp
kubectl -n hw4 logs deployment/app -c wait-for-db
kubectl -n hw4 logs deployment/app -c app
kubectl -n hw4 logs deployment/nginx
kubectl -n hw4 logs statefulset/db
kubectl -n hw4 describe pvc pgdata-db-0
```

После изменения исходников приложения нужно пересобрать и загрузить образ,
затем выполнить `kubectl -n hw4 rollout restart deployment/app`.
При изменении конфигурации применяется `kubectl apply -k .`: Kustomize добавляет
хеш к именам ConfigMap и Secret, обновляя ссылки в шаблонах Pod.

## Результаты проверки

Проверка выполнена 10 декабря 2026 года в одноузловом кластере kind на arm64.
Узел был ограничен 2 CPU и 2 GiB памяти; при проверке потребление памяти
составляло около 800 MiB.

| Проверка | Результат |
| --- | --- |
| Узел Kubernetes | `Ready`, Kubernetes v1.37.0 |
| Nginx, приложение и PostgreSQL | Три Pod в состоянии `Running`, `READY 1/1` |
| Постоянное хранилище | PVC `pgdata-db-0` в состоянии `Bound` |
| Процесс приложения | UID/GID `10001` |
| `curl` с хоста через Nginx | HTTP 200, `database: ok` |
| `curl` из временного Pod к `http://nginx/health` | HTTP 200, `database: ok` |
| Создание заметки | HTTP 201 |
| Пересоздание Pod PostgreSQL | UID Pod изменился, созданная запись сохранилась |

Скриншоты содержат браузерное представление фактического вывода команд:

- [Статус Kubernetes и HTTP 200 с хоста](screenshots/status.jpg).
- [curl внутри кластера и сохранение данных](screenshots/requests.jpg).
- [Полный текст команд и результатов](screenshots/verification.txt).

После проверки тестовый кластер и созданные для него ресурсы удалены.

## Удаление стенда

Завершить `port-forward` сочетанием Ctrl+C и выполнить:

```bash
kind delete cluster --name hw4 --kubeconfig "$PWD/.local/kubeconfig"
docker image rm design-hw4-app:1.0
```

Удаление кластера уничтожает тестовую БД. Образы и файлы других лабораторных
не относятся к этому стенду.
