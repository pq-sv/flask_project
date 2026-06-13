# Электронная библиотека — вариант 2

Flask-приложение для АИС «Электронная библиотека».

Реализовано:

- книги, жанры, обложки, рецензии;
- роли: Администратор, Модератор, Пользователь;
- вход/выход через Flask-Login;
- права доступа к созданию, редактированию и удалению книг;
- Markdown + санитайзер для описаний и рецензий;
- вариант 2: подборки книг пользователя;
- тесты.

## Данные для входа

Администратор:

```text
admin / Admin123
```

Модератор:

```text
moder / Moder123
```

Пользователь:

```text
user / User12345
```

## Локальный запуск

```bash
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python -m pytest tests/
python app.py
```

Открыть: <http://127.0.0.1:5000/>

## Render

Если репозиторий содержит папку `app`, настройки Render:

```text
Root Directory: app
Build Command: pip install -r requirements.txt
Start Command: gunicorn app:app
```
