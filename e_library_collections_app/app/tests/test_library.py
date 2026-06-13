import io
from pathlib import Path

import pytest

from app import Book, Collection, Cover, Genre, Review, User, create_app, db


def make_svg_bytes(label="cover"):
    return f"<svg xmlns='http://www.w3.org/2000/svg'><text>{label}</text></svg>".encode()


@pytest.fixture()
def app(tmp_path):
    test_app = create_app({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'test.sqlite3'}",
        "UPLOAD_FOLDER": str(tmp_path / "covers"),
        "SECRET_KEY": "test-key",
    })
    ctx = test_app.app_context()
    ctx.push()
    yield test_app
    db.session.remove()
    db.drop_all()
    ctx.pop()


@pytest.fixture()
def client(app):
    return app.test_client()


def login(client, login="admin", password="Admin123"):
    return client.post("/login/", data={"login": login, "password": password}, follow_redirects=True)


def test_index_available_for_anonymous(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Flask на практике" in response.get_data(as_text=True)
    assert "Просмотр" in response.get_data(as_text=True)


def test_login_success_admin(client):
    response = login(client)
    html = response.get_data(as_text=True)
    assert "Вы успешно вошли в систему" in html
    assert "Админов Админ Админович" in html


def test_login_failure(client):
    response = client.post("/login/", data={"login": "bad", "password": "bad"}, follow_redirects=True)
    assert "Невозможно аутентифицироваться" in response.get_data(as_text=True)


def test_anonymous_redirected_from_create_book(client):
    response = client.get("/books/create/", follow_redirects=True)
    html = response.get_data(as_text=True)
    assert "Для выполнения данного действия необходимо пройти процедуру аутентификации" in html
    assert "Вход" in html


def test_user_has_no_right_to_create_book(client):
    login(client, "user", "User12345")
    response = client.get("/books/create/", follow_redirects=True)
    assert "У вас недостаточно прав для выполнения данного действия" in response.get_data(as_text=True)


def test_admin_sees_create_and_delete_buttons(client):
    login(client)
    response = client.get("/")
    html = response.get_data(as_text=True)
    assert "Добавить книгу" in html
    assert "Удалить" in html


def test_moderator_sees_edit_but_not_delete(client):
    login(client, "moder", "Moder123")
    response = client.get("/")
    html = response.get_data(as_text=True)
    assert "Редактирование" in html
    assert "Удалить" not in html


def test_user_sees_collections_link_but_not_book_admin_actions(client):
    login(client, "user", "User12345")
    response = client.get("/")
    html = response.get_data(as_text=True)
    assert "Мои подборки" in html
    assert "Добавить книгу" not in html
    assert "Удалить" not in html


def test_admin_can_create_book(client, app):
    login(client)
    genre_id = Genre.query.first().id
    response = client.post(
        "/books/create/",
        data={
            "title": "Новая книга",
            "description": "Описание **книги**",
            "year": "2025",
            "publisher": "Издательство",
            "author": "Автор",
            "pages": "123",
            "genres": [str(genre_id)],
            "cover": (io.BytesIO(make_svg_bytes("new")), "cover.svg"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "Книга успешно добавлена" in response.get_data(as_text=True)
    assert Book.query.filter_by(title="Новая книга").first() is not None


def test_create_book_validation_errors(client):
    login(client)
    response = client.post("/books/create/", data={}, follow_redirects=True)
    html = response.get_data(as_text=True)
    assert "Поле не может быть пустым" in html
    assert "is-invalid" in html


def test_moderator_can_edit_book(client):
    login(client, "moder", "Moder123")
    book = Book.query.first()
    genre_id = Genre.query.first().id
    response = client.post(
        f"/books/{book.id}/edit/",
        data={
            "title": "Отредактированная книга",
            "description": book.description,
            "year": str(book.year),
            "publisher": book.publisher,
            "author": book.author,
            "pages": str(book.pages),
            "genres": [str(genre_id)],
        },
        follow_redirects=True,
    )
    assert "Данные книги успешно обновлены" in response.get_data(as_text=True)
    assert Book.query.get(book.id).title == "Отредактированная книга"


def test_admin_can_delete_book(client, app):
    login(client)
    book = Book.query.first()
    book_id = book.id
    response = client.post(f"/books/{book_id}/delete/", follow_redirects=True)
    assert "Книга успешно удалена" in response.get_data(as_text=True)
    assert Book.query.get(book_id) is None


def test_show_book_renders_markdown_and_reviews(client):
    book = Book.query.first()
    response = client.get(f"/books/{book.id}/")
    html = response.get_data(as_text=True)
    assert "<strong>Flask</strong>" in html
    assert "Отличная книга для старта" in html


def test_authenticated_user_can_create_review_once(client):
    login(client, "moder", "Moder123")
    book = Book.query.order_by(Book.id.desc()).first()
    response = client.post(
        f"/books/{book.id}/reviews/create/",
        data={"rating": "4", "text": "Хорошая **рецензия**"},
        follow_redirects=True,
    )
    assert "Рецензия успешно добавлена" in response.get_data(as_text=True)
    assert Review.query.filter_by(book_id=book.id, rating=4).first() is not None
    response = client.get(f"/books/{book.id}/reviews/create/", follow_redirects=True)
    assert "Вы уже оставляли рецензию" in response.get_data(as_text=True)


def test_review_validation(client):
    login(client, "moder", "Moder123")
    book = Book.query.order_by(Book.id.desc()).first()
    response = client.post(f"/books/{book.id}/reviews/create/", data={"rating": "9", "text": ""}, follow_redirects=True)
    html = response.get_data(as_text=True)
    assert "Выберите оценку от 0 до 5" in html
    assert "Поле не может быть пустым" in html


def test_user_can_create_collection(client):
    login(client, "user", "User12345")
    response = client.post("/collections/create/", data={"title": "Любимое"}, follow_redirects=True)
    assert "Подборка успешно добавлена" in response.get_data(as_text=True)
    assert Collection.query.filter_by(title="Любимое").first() is not None


def test_collection_creation_requires_user_role(client):
    login(client, "moder", "Moder123")
    response = client.post("/collections/create/", data={"title": "Чужое"}, follow_redirects=True)
    assert "У вас недостаточно прав" in response.get_data(as_text=True)


def test_user_can_add_book_to_own_collection(client):
    login(client, "user", "User12345")
    client.post("/collections/create/", data={"title": "На потом"}, follow_redirects=True)
    collection = Collection.query.filter_by(title="На потом").first()
    book = Book.query.first()
    response = client.post(f"/books/{book.id}/collections/add/", data={"collection_id": collection.id}, follow_redirects=True)
    assert "Книга успешно добавлена в подборку" in response.get_data(as_text=True)
    assert book in collection.books


def test_collection_page_shows_books(client):
    login(client, "user", "User12345")
    client.post("/collections/create/", data={"title": "Для учёбы"}, follow_redirects=True)
    collection = Collection.query.filter_by(title="Для учёбы").first()
    book = Book.query.first()
    collection.books.append(book)
    db.session.commit()
    response = client.get(f"/collections/{collection.id}/")
    html = response.get_data(as_text=True)
    assert "Для учёбы" in html
    assert book.title in html


def test_user_cannot_open_another_user_collection(client):
    login(client, "user", "User12345")
    user = User.query.filter_by(login="user").first()
    admin = User.query.filter_by(login="admin").first()
    collection = Collection(title="Админская", user=admin)
    db.session.add(collection)
    db.session.commit()
    response = client.get(f"/collections/{collection.id}/", follow_redirects=True)
    assert "У вас недостаточно прав" in response.get_data(as_text=True)


def test_cover_file_endpoint(client):
    cover = Cover.query.first()
    response = client.get(f"/covers/{cover.filename}")
    assert response.status_code == 200
