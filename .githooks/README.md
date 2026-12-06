# Локальные git-хуки

Повторяют шаги CI (`.github/workflows/smoke.yml`), чтобы ошибка всплывала до пуша.

| Хук | Когда | Что запускает |
|-----|-------|---------------|
| `pre-commit` | перед каждым коммитом | `unittest` (`tests/`) |
| `pre-push` | перед каждым пушем | `py_compile`, dice smoke, `unittest`, XP smoke |

## Установка

Один раз после клонирования:

```bash
python scripts/install_hooks.py
```

Скрипт выставляет `core.hooksPath=.githooks` и делает хуки исполняемыми. На Windows это не обязательно, на Linux/macOS — нужно.

Проверить, что включено:

```bash
git config --get core.hooksPath   # должно вывести .githooks
```

## Обход

```bash
git commit --no-verify
git push --no-verify
```

## Почему не `.git/hooks`

Файлы в `.git/hooks` не версионируются и теряются при клонировании. Каталог `.githooks` хранится в репозитории, а `core.hooksPath` указывает git использовать его.
