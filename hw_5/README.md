# Отчет по лабораторной работе №5: CI/CD с Jenkins, Nexus и Ansible

## Цель и состав проекта

Разработаны две Jenkins Pipeline job: сборка приложения с проверками и публикацией
артефакта в Nexus, а также скачивание конкретной версии и ее деплой через Ansible.
Исходный код и код деплоя находятся в одном репозитории
`fl4cko11/design_software`, в каталоге `hw_5`.

Приложение написано на Java 17 и использует встроенный HTTP-сервер JDK.
Runtime-зависимости отсутствуют. `/health` возвращает состояние и версию
развернутого артефакта, `/` — сообщение из конфигурации. Это отдельное приложение
данной лабораторной; для его запуска PostgreSQL и Nginx не требуются.

```text
Git → hw5-build → Maven build → Checkstyle → JUnit 5 → Allure
    → Nexus raw: JAR + SHA-256
    → hw5-deploy → download + SHA-256 verification → Ansible over SSH
    → JRE 17 + Supervisor → start.sh → /health
```

| Каталог | Назначение |
| --- | --- |
| `app/` | Исходники Java, JUnit-тесты, Maven и Checkstyle |
| `jenkins/Jenkinsfile.build` | Pipeline сборки и публикации |
| `jenkins/Jenkinsfile.deploy` | Pipeline скачивания и деплоя |
| `ci/nexus.py` | Передача JAR и SHA-256 в Nexus raw (hosted) |
| `ci/inventory.py` | Формирование Ansible inventory из параметров job |
| `ansible/` | Плейбук, роль деплоя, конфигурация и shell-скрипт запуска |
| `local/` | Легковесный стенд для проверки Maven и SSH-деплоя |
| `verification/` | Проверки клиента хранилища и результаты локальной проверки |

Вместо отдельного SonarQube используется статический анализатор Checkstyle.
Правила проверяют неиспользуемые импорты, wildcard-импорты, обязательные скобки,
пустые инструкции, длину строк и другие ошибки оформления кода. Нарушение
останавливает pipeline до публикации артефакта.

## Настройка Jenkins

Нужен существующий Jenkins с Linux-агентом и доступом к Git, Nexus и SSH-хосту.
Для build job на агенте требуется Python 3; для deploy job — Python 3.11–3.13,
`ansible-core==2.19.0` и OpenSSH client.

Необходимые плагины:

- Pipeline и Pipeline: Declarative;
- Git;
- Credentials Binding и SSH Credentials;
- JUnit;
- Allure Jenkins Plugin.

В **Manage Jenkins → Tools** настроены следующие имена инструментов:

| Инструмент | Имя | Версия |
| --- | --- | --- |
| JDK | `jdk17` | Java 17 |
| Maven | `maven3` | Maven 3.9.x |
| Allure Commandline | `allure2` | Allure 2.29.0 |

Директива `tools` в Jenkinsfile задает `JAVA_HOME` и дополняет `PATH` автоматически.
Абсолютные пути установки инструментов в коде не зафиксированы.

В **Manage Jenkins → Credentials** необходимо создать:

| ID | Тип | Содержимое |
| --- | --- | --- |
| `nexus_cred` | Username with password | Учетная запись Nexus для репозитория `lab5-raw` |
| `deploy_ssh` | SSH Username with private key | Пользователь и ключ доступа к хосту деплоя |
| `deploy_known_hosts` | Secret file | Проверенный `known_hosts` для этого SSH-хоста |

Пользователь SSH должен иметь административные права: root либо sudo без пароля.
Ключ хоста в `known_hosts` должен соответствовать параметрам хоста и SSH-порта.
Парольный вход и отключение проверки ключей хоста в pipeline не используются.
Credentials передаются через `withCredentials`, а не записываются в исходники.
Для приватного Git-репозитория отдельно указываются SCM credentials при создании job.

## Подготовка Nexus

В существующем Nexus Repository Manager создается репозиторий:

- **Repositories → Create repository → raw (hosted)**;
- Name: `lab5-raw`;
- Blob store: `default`;
- Deployment policy: **Disable redeploy**.

Пользователю Nexus выдаются права `read`, `browse`, `add`, `edit` только на этот
репозиторий. Его логин и пароль сохраняются в Jenkins credential `nexus_cred`.
URL `http://nexus:8081` в параметрах является адресом примера. Его необходимо
заменить на фактический адрес Nexus, доступный Jenkins-агенту.

Build job создает отдельный путь для каждой версии:

```text
/repository/lab5-raw/hw5/build-<BUILD_NUMBER>-<12 символов Git SHA>/
    hw5-app-build-<BUILD_NUMBER>-<Git SHA>.jar
    hw5-app-build-<BUILD_NUMBER>-<Git SHA>.jar.sha256
```

Загрузка выполняется HTTP PUT, скачивание — HTTP GET. Пароль передается в
Authorization header и не включается в URL или аргументы процессов.
После скачивания проверяется SHA-256. Перенаправления HTTP запрещены,
чтобы credentials не передавались по другому адресу.

## Создание pipeline job

Создаются две job типа **Pipeline**, с **Definition → Pipeline script from SCM**,
SCM **Git** и URL этого репозитория:

```text
https://github.com/fl4cko11/design_software.git
```

В поле Branch Specifier указывается ветка, в которой закоммичен каталог `hw_5`.

| Job | Script Path |
| --- | --- |
| `hw5-build` | `hw_5/jenkins/Jenkinsfile.build` |
| `hw5-deploy` | `hw_5/jenkins/Jenkinsfile.deploy` |

### Job сборки

Стадии build pipeline:

1. Checkout исходников и формирование версии по номеру сборки и Git SHA.
2. Проверка Java, Maven и Python на агенте.
3. Сборка исполняемого JAR.
4. Статический анализ Checkstyle.
5. Юнит-тесты JUnit 5 с результатами в `app/target/allure-results`.
6. Публикация JUnit-результатов и формирование Allure-отчета в Jenkins.
7. Проверка результата тестов: при ошибке публикация и деплой блокируются.
8. Загрузка JAR и SHA-256 в Nexus.
9. При включенном параметре — запуск deploy job с точной версией артефакта.

Allure-отчет формируется и при падении тестов: код возврата Maven проверяется
после генерации отчета. В Jenkins также архивируются JAR, XML Checkstyle и
исходные Allure-результаты. Наличие JAR в Jenkins archive не означает успешное
прохождение проверок; в Nexus публикуются только прошедшие pipeline артефакты.

Первый запуск выполняется с `DEPLOY_AFTER_BUILD=false`. Для полной цепочки после
настройки доступа к серверу указываются `DEPLOY_HOST`, `DEPLOY_PORT`, имя deploy
job и `DEPLOY_AFTER_BUILD=true`. Дополнительно задаются реальные `NEXUS_URL` и
`NEXUS_REPOSITORY`.

### Job деплоя

Параметры:

- `ARTIFACT_VERSION` — точная версия, созданная build job;
- `SOURCE_COMMIT` — коммит кода деплоя; передается build job автоматически;
- `NEXUS_URL`, `NEXUS_REPOSITORY` — адрес и raw-репозиторий;
- `DEPLOY_HOST`, `DEPLOY_PORT` — DNS-имя/IPv4 и SSH-порт сервера;
- `APP_PORT` — HTTP-порт приложения, по умолчанию `8080`.

Deploy pipeline скачивает JAR и checksum из Nexus, проверяет целостность,
формирует inventory и запускает `ansible-playbook`. При автоматическом запуске
код Ansible берется из того же Git-коммита, что и исходники build job. При ручном
запуске с пустым `SOURCE_COMMIT` используется ветка, настроенная в SCM job.

Роль Ansible проверяет ОС и параметры, устанавливает Python, JRE 17 и Supervisor,
создает системного пользователя `hw5app`, размещает JAR в
`/opt/hw5/releases/<version>/`, настраивает окружение и переключает ссылку
`/opt/hw5/current`. Supervisor запускает shell-скрипт `start.sh` от пользователя
приложения. Память JVM ограничена 96 MiB. Сборка на сервере деплоя не выполняется.

В конце Ansible проверяет HTTP 200 и точное совпадение версии в `/health`.
Локальная копия скачанного JAR и сгенерированный inventory удаляются в `post` job.

## Локальная сборка и отчеты

При установленных Java 17 и Maven:

```bash
cd hw_5/app
mvn -B -ntp clean verify
mvn -B -ntp allure:report
java -Xmx96m -jar target/hw5-app.jar
```

В другом терминале:

```bash
curl -i http://127.0.0.1:8080/health
```

Ожидается HTTP 200 и `{"status":"ok","version":"dev"}`.
Отчеты:

- `target/surefire-reports/` — результаты JUnit;
- `target/allure-results/` — данные Allure;
- `target/site/allure-maven-plugin/index.html` — локальный HTML-отчет;
- `target/checkstyle-result.xml` — статический анализ.

Для просмотра Allure-отчета через HTTP:

```bash
python3 -m http.server 8086 --directory target/site/allure-maven-plugin
```

## Локальный SSH-стенд

Стенд запускает только Maven/Ansible runner и чистый SSH-сервер. Для runner
заданы 1 CPU и 640 MiB памяти, для target — 1 CPU и 384 MiB. Jenkins, Nexus и
SonarQube в этом стенде не запускаются.

Из `hw_5`:

```bash
mkdir -p .local/keys
ssh-keygen -q -t ed25519 -N '' -f .local/keys/deploy
docker compose -p hw5-check -f local/compose.yaml up -d --build
docker compose -p hw5-check -f local/compose.yaml exec -T runner \
  mvn -B -ntp -f app/pom.xml clean verify allure:report
```

Подготовка локального артефакта и тестового inventory:

```bash
docker compose -p hw5-check -f local/compose.yaml exec -T runner sh -c '
  mkdir -p downloads
  cp app/target/hw5-app.jar downloads/app.jar
  DEPLOY_HOST=target SSH_USER=root ARTIFACT_VERSION=local-1 python3 ci/inventory.py
  ssh-keyscan target > .local/known_hosts
'
docker compose -p hw5-check -f local/compose.yaml exec -T \
  -e ANSIBLE_PRIVATE_KEY_FILE=/work/hw_5/.local/keys/deploy \
  -e 'ANSIBLE_SSH_COMMON_ARGS=-o StrictHostKeyChecking=yes -o UserKnownHostsFile=/work/hw_5/.local/known_hosts' \
  runner ansible-playbook -i .local/inventory.json ansible/site.yml
curl -i http://127.0.0.1:8085/health
```

Для этого изолированного тестового контейнера host key фиксируется через
`ssh-keyscan` внутри Docker-сети. В Jenkins используется заранее проверенный
`known_hosts` из credential. Локальный тест использует собранный JAR напрямую;
это проверка Ansible, а не публикация в Nexus.

Клиент Nexus проверяется отдельно на временном HTTP stub:

```bash
python3 -m unittest discover -s verification -v
```

Тесты проверяют передачу файла, отказ при неверном пароле, отсутствие артефакта,
некорректную версию и блокировку поврежденного JAR по SHA-256.

## Результаты проверки

Проверка выполнена 10 декабря 2026 года на arm64 в локальном ограниченном стенде.

| Проверка | Результат |
| --- | --- |
| Java 17 / Maven 3.9.9 | Исполняемый JAR успешно собран |
| JUnit 5 | 15 тестов, 0 ошибок, 0 падений |
| Checkstyle | 0 нарушений |
| Allure 2.29.0 | HTML-отчет сформирован, 15 passed |
| Клиент Nexus на HTTP stub | 5 проверок прошли, поврежденный файл отклонен |
| Jenkinsfile | Оба файла прошли синтаксический разбор Groovy 4.0.24 |
| Ansible на чистом SSH-контейнере | `failed=0`, приложение запущено |
| Повторный запуск Ansible | `changed=0`, `failed=0` |
| `/health` после деплоя | HTTP 200, версия `local-1` |

Фактический вывод сохранен в [verification/results.txt](verification/results.txt),
статистика локального Allure-отчета — в
[verification/allure-summary.json](verification/allure-summary.json).

Локальные проверки не включают полный запуск job на Jenkins и передачу в
реальный Nexus. Для этой интеграции необходимы работающие Jenkins/Nexus,
настроенные инструменты и credentials, описанные выше. Синтаксический разбор
Groovy не заменяет проверку Declarative Pipeline и плагинов самим Jenkins.
После проверки локальные контейнеры, тестовые ключи и результаты сборки удалены.

## Очистка локального стенда

```bash
docker compose -p hw5-check -f local/compose.yaml down --volumes --rmi local
```

Временные ключи и inventory находятся в игнорируемом Git каталоге `.local/`.
Для повторной проверки плейбука можно использовать прежний контейнер: при
отсутствии изменений ожидается `changed=0`.
