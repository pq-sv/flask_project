from __future__ import annotations

import hashlib
import os
import re
import uuid
from datetime import datetime
from functools import wraps
from pathlib import Path
from typing import Iterable

import bleach
import markdown
from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from flask_login import (
    LoginManager,
    UserMixin,
    current_user,
    login_required,
    login_user,
    logout_user,
)
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import func
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = BASE_DIR / "instance" / "library.sqlite3"
COVERS_DIR = BASE_DIR / "static" / "covers"
ALLOWED_IMAGE_MIMES = {"image/jpeg", "image/png", "image/gif", "image/webp", "image/svg+xml"}
ALLOWED_MARKDOWN_TAGS = list(bleach.sanitizer.ALLOWED_TAGS) + [
    "p",
    "br",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "pre",
    "span",
    "img",
    "table",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
]
ALLOWED_MARKDOWN_ATTRS = {
    **bleach.sanitizer.ALLOWED_ATTRIBUTES,
    "a": ["href", "title", "rel"],
    "img": ["src", "alt", "title"],
}


db = SQLAlchemy()
login_manager = LoginManager()
login_manager.login_view = "login"
login_manager.login_message = "Для выполнения данного действия необходимо пройти процедуру аутентификации"
login_manager.login_message_category = "warning"

book_genres = db.Table(
    "book_genres",
    db.Column("book_id", db.Integer, db.ForeignKey("books.id", ondelete="CASCADE"), primary_key=True),
    db.Column("genre_id", db.Integer, db.ForeignKey("genres.id", ondelete="CASCADE"), primary_key=True),
)

collection_books = db.Table(
    "collection_books",
    db.Column("collection_id", db.Integer, db.ForeignKey("collections.id", ondelete="CASCADE"), primary_key=True),
    db.Column("book_id", db.Integer, db.ForeignKey("books.id", ondelete="CASCADE"), primary_key=True),
)


class Role(db.Model):
    __tablename__ = "roles"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(64), nullable=False, unique=True)
    description = db.Column(db.Text, nullable=False)

    users = db.relationship("User", back_populates="role")


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    login = db.Column(db.String(64), nullable=False, unique=True)
    password_hash = db.Column(db.String(255), nullable=False)
    last_name = db.Column(db.String(128), nullable=False)
    first_name = db.Column(db.String(128), nullable=False)
    middle_name = db.Column(db.String(128), nullable=True)
    role_id = db.Column(db.Integer, db.ForeignKey("roles.id"), nullable=False)

    role = db.relationship("Role", back_populates="users")
    reviews = db.relationship("Review", back_populates="user", cascade="all, delete-orphan")
    collections = db.relationship("Collection", back_populates="user", cascade="all, delete-orphan")

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    @property
    def full_name(self) -> str:
        parts = [self.last_name, self.first_name, self.middle_name]
        return " ".join(part for part in parts if part)

    @property
    def role_name(self) -> str:
        return self.role.name if self.role else ""


class Genre(db.Model):
    __tablename__ = "genres"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(128), nullable=False, unique=True)

    books = db.relationship("Book", secondary=book_genres, back_populates="genres")


class Book(db.Model):
    __tablename__ = "books"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text, nullable=False)
    year = db.Column(db.Integer, nullable=False)
    publisher = db.Column(db.String(255), nullable=False)
    author = db.Column(db.String(255), nullable=False)
    pages = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    genres = db.relationship("Genre", secondary=book_genres, back_populates="books")
    cover = db.relationship("Cover", back_populates="book", cascade="all, delete-orphan", uselist=False)
    reviews = db.relationship("Review", back_populates="book", cascade="all, delete-orphan")
    collections = db.relationship("Collection", secondary=collection_books, back_populates="books")

    @property
    def average_rating(self) -> str:
        if not self.reviews:
            return "—"
        return f"{sum(review.rating for review in self.reviews) / len(self.reviews):.1f}"

    @property
    def review_count(self) -> int:
        return len(self.reviews)

    @property
    def genre_names(self) -> str:
        return ", ".join(genre.name for genre in self.genres) or "—"

    @property
    def description_html(self) -> str:
        raw_html = markdown.markdown(self.description, extensions=["extra", "nl2br"])
        return bleach.clean(raw_html, tags=ALLOWED_MARKDOWN_TAGS, attributes=ALLOWED_MARKDOWN_ATTRS)


class Cover(db.Model):
    __tablename__ = "covers"

    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(255), nullable=False)
    mime_type = db.Column(db.String(128), nullable=False)
    md5_hash = db.Column(db.String(32), nullable=False, index=True)
    book_id = db.Column(db.Integer, db.ForeignKey("books.id", ondelete="CASCADE"), nullable=False)

    book = db.relationship("Book", back_populates="cover")


class Review(db.Model):
    __tablename__ = "reviews"

    id = db.Column(db.Integer, primary_key=True)
    book_id = db.Column(db.Integer, db.ForeignKey("books.id", ondelete="CASCADE"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    rating = db.Column(db.Integer, nullable=False)
    text = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    book = db.relationship("Book", back_populates="reviews")
    user = db.relationship("User", back_populates="reviews")

    __table_args__ = (db.UniqueConstraint("book_id", "user_id", name="unique_review_per_book_user"),)

    @property
    def text_html(self) -> str:
        raw_html = markdown.markdown(self.text, extensions=["extra", "nl2br"])
        return bleach.clean(raw_html, tags=ALLOWED_MARKDOWN_TAGS, attributes=ALLOWED_MARKDOWN_ATTRS)


class Collection(db.Model):
    __tablename__ = "collections"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(255), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    user = db.relationship("User", back_populates="collections")
    books = db.relationship("Book", secondary=collection_books, back_populates="collections")

    __table_args__ = (db.UniqueConstraint("title", "user_id", name="unique_collection_title_per_user"),)


@login_manager.user_loader
def load_user(user_id: str) -> User | None:
    if not user_id.isdigit():
        return None
    return db.session.get(User, int(user_id))


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-secret-key-for-lab"),
        SQLALCHEMY_DATABASE_URI=os.environ.get("DATABASE_URL", f"sqlite:///{DEFAULT_DB_PATH}"),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        UPLOAD_FOLDER=str(COVERS_DIR),
        MAX_CONTENT_LENGTH=8 * 1024 * 1024,
        PER_PAGE=10,
    )
    if test_config:
        app.config.update(test_config)

    db.init_app(app)
    login_manager.init_app(app)

    with app.app_context():
        Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)
        Path(app.instance_path).mkdir(parents=True, exist_ok=True)
        db.create_all()
        seed_data(app)

    register_routes(app)
    register_template_helpers(app)
    return app


def register_template_helpers(app: Flask) -> None:
    @app.template_filter("datetime")
    def format_datetime(value: datetime | None) -> str:
        if not value:
            return ""
        return value.strftime("%d.%m.%Y %H:%M:%S")

    @app.context_processor
    def inject_permissions():
        return {"can": can}


def role_required(*roles: str):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if not current_user.is_authenticated:
                return redirect(url_for("login", next=request.full_path))
            if current_user.role_name not in roles:
                flash("У вас недостаточно прав для выполнения данного действия", "danger")
                return redirect(url_for("index"))
            return view(*args, **kwargs)
        return wrapped
    return decorator


def can(action: str, book: Book | None = None) -> bool:
    if action == "view_book":
        return True
    if not current_user.is_authenticated:
        return False
    role = current_user.role_name
    if action in {"create_book", "delete_book"}:
        return role == "Администратор"
    if action == "edit_book":
        return role in {"Администратор", "Модератор"}
    if action == "create_review":
        return role in {"Администратор", "Модератор", "Пользователь"}
    if action == "collections":
        return role == "Пользователь"
    return False


def sanitize_markdown_text(value: str) -> str:
    html = markdown.markdown(value or "", extensions=["extra", "nl2br"])
    clean_html = bleach.clean(html, tags=ALLOWED_MARKDOWN_TAGS, attributes=ALLOWED_MARKDOWN_ATTRS)
    # Store sanitized Markdown-ish text as safe plain source by stripping disallowed script fragments.
    # Rendering will sanitize once again.
    return bleach.clean(value or "", tags=[], strip=True).strip()


def parse_int(value: str, field: str, errors: dict[str, str]) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        errors[field] = "Введите целое число"
        return None


def validate_book_form(form, is_create: bool = True) -> tuple[dict, dict[str, str]]:
    errors: dict[str, str] = {}
    title = (form.get("title") or "").strip()
    description = (form.get("description") or "").strip()
    publisher = (form.get("publisher") or "").strip()
    author = (form.get("author") or "").strip()
    year = parse_int(form.get("year"), "year", errors)
    pages = parse_int(form.get("pages"), "pages", errors)
    genre_ids = [int(g) for g in form.getlist("genres") if g.isdigit()]

    if not title:
        errors["title"] = "Поле не может быть пустым"
    if not description:
        errors["description"] = "Поле не может быть пустым"
    if not publisher:
        errors["publisher"] = "Поле не может быть пустым"
    if not author:
        errors["author"] = "Поле не может быть пустым"
    if year is not None and (year < 1 or year > datetime.now().year + 1):
        errors["year"] = "Введите корректный год"
    if pages is not None and pages <= 0:
        errors["pages"] = "Количество страниц должно быть положительным"
    if not genre_ids:
        errors["genres"] = "Выберите хотя бы один жанр"

    return {
        "title": title,
        "description": sanitize_markdown_text(description),
        "publisher": publisher,
        "author": author,
        "year": year,
        "pages": pages,
        "genre_ids": genre_ids,
    }, errors


def save_cover(file_storage, book: Book, upload_folder: str) -> Cover:
    if not file_storage or not file_storage.filename:
        raise ValueError("Необходимо загрузить обложку книги")
    data = file_storage.read()
    file_storage.seek(0)
    if not data:
        raise ValueError("Файл обложки пустой")

    mime_type = file_storage.mimetype or "application/octet-stream"
    if mime_type not in ALLOWED_IMAGE_MIMES:
        raise ValueError("Обложка должна быть изображением")

    md5_hash = hashlib.md5(data).hexdigest()
    ext = Path(secure_filename(file_storage.filename)).suffix.lower() or ".bin"
    filename = f"{uuid.uuid4().hex}{ext}"
    cover = Cover(filename=filename, mime_type=mime_type, md5_hash=md5_hash, book=book)
    db.session.add(cover)
    db.session.flush()

    # Save file after DB record is available. Filename uses the cover id to avoid duplicates by user filenames.
    filename = f"{cover.id}{ext}"
    cover.filename = filename
    Path(upload_folder).mkdir(parents=True, exist_ok=True)
    with open(Path(upload_folder) / filename, "wb") as out:
        out.write(data)
    return cover


def delete_cover_file(cover: Cover | None, upload_folder: str) -> None:
    if cover and cover.filename:
        path = Path(upload_folder) / cover.filename
        if path.exists():
            path.unlink()


def register_routes(app: Flask) -> None:
    @app.route("/")
    def index():
        page = request.args.get("page", 1, type=int)
        pagination = Book.query.order_by(Book.year.desc(), Book.created_at.desc()).paginate(
            page=page,
            per_page=app.config["PER_PAGE"],
            error_out=False,
        )
        return render_template("index.html", pagination=pagination, books=pagination.items)

    @app.route("/login/", methods=["GET", "POST"])
    def login():
        if current_user.is_authenticated:
            return redirect(url_for("index"))
        if request.method == "POST":
            login_value = (request.form.get("login") or "").strip()
            password = request.form.get("password") or ""
            remember = bool(request.form.get("remember"))
            user = User.query.filter_by(login=login_value).first()
            if user and user.check_password(password):
                login_user(user, remember=remember)
                flash("Вы успешно вошли в систему", "success")
                next_page = request.args.get("next")
                return redirect(next_page or url_for("index"))
            flash("Невозможно аутентифицироваться с указанными логином и паролем", "danger")
        return render_template("login.html")

    @app.route("/logout/")
    @login_required
    def logout():
        logout_user()
        flash("Вы вышли из системы", "info")
        return redirect(request.referrer or url_for("index"))

    @app.route("/covers/<path:filename>")
    def cover_file(filename: str):
        return send_from_directory(app.config["UPLOAD_FOLDER"], filename)

    @app.route("/books/create/", methods=["GET", "POST"])
    @role_required("Администратор")
    def create_book():
        genres = Genre.query.order_by(Genre.name).all()
        errors: dict[str, str] = {}
        form_data = {}
        if request.method == "POST":
            form_data, errors = validate_book_form(request.form, is_create=True)
            cover_file_storage = request.files.get("cover")
            if not cover_file_storage or not cover_file_storage.filename:
                errors["cover"] = "Необходимо загрузить обложку книги"
            if not errors:
                try:
                    book = Book(
                        title=form_data["title"],
                        description=form_data["description"],
                        year=form_data["year"],
                        publisher=form_data["publisher"],
                        author=form_data["author"],
                        pages=form_data["pages"],
                    )
                    book.genres = Genre.query.filter(Genre.id.in_(form_data["genre_ids"])).all()
                    db.session.add(book)
                    db.session.flush()
                    save_cover(cover_file_storage, book, app.config["UPLOAD_FOLDER"])
                    db.session.commit()
                    flash("Книга успешно добавлена", "success")
                    return redirect(url_for("show_book", book_id=book.id))
                except Exception:
                    db.session.rollback()
                    flash("При сохранении данных возникла ошибка. Проверьте корректность введённых данных.", "danger")
        return render_template("book_form.html", title="Добавление книги", genres=genres, errors=errors, form_data=form_data, book=None, mode="create")

    @app.route("/books/<int:book_id>/edit/", methods=["GET", "POST"])
    @role_required("Администратор", "Модератор")
    def edit_book(book_id: int):
        book = db.get_or_404(Book, book_id)
        genres = Genre.query.order_by(Genre.name).all()
        errors: dict[str, str] = {}
        form_data = {
            "title": book.title,
            "description": book.description,
            "year": book.year,
            "publisher": book.publisher,
            "author": book.author,
            "pages": book.pages,
            "genre_ids": [genre.id for genre in book.genres],
        }
        if request.method == "POST":
            form_data, errors = validate_book_form(request.form, is_create=False)
            if not errors:
                try:
                    book.title = form_data["title"]
                    book.description = form_data["description"]
                    book.year = form_data["year"]
                    book.publisher = form_data["publisher"]
                    book.author = form_data["author"]
                    book.pages = form_data["pages"]
                    book.genres = Genre.query.filter(Genre.id.in_(form_data["genre_ids"])).all()
                    db.session.commit()
                    flash("Данные книги успешно обновлены", "success")
                    return redirect(url_for("show_book", book_id=book.id))
                except Exception:
                    db.session.rollback()
                    flash("При сохранении данных возникла ошибка. Проверьте корректность введённых данных.", "danger")
        return render_template("book_form.html", title="Редактирование книги", genres=genres, errors=errors, form_data=form_data, book=book, mode="edit")

    @app.route("/books/<int:book_id>/delete/", methods=["POST"])
    @role_required("Администратор")
    def delete_book(book_id: int):
        book = db.get_or_404(Book, book_id)
        try:
            delete_cover_file(book.cover, app.config["UPLOAD_FOLDER"])
            db.session.delete(book)
            db.session.commit()
            flash("Книга успешно удалена", "success")
        except Exception:
            db.session.rollback()
            flash("При удалении книги возникла ошибка", "danger")
        return redirect(url_for("index"))

    @app.route("/books/<int:book_id>/")
    def show_book(book_id: int):
        book = db.get_or_404(Book, book_id)
        reviews = Review.query.filter_by(book_id=book.id).order_by(Review.created_at.desc()).all()
        user_review = None
        user_collections = []
        if current_user.is_authenticated:
            user_review = Review.query.filter_by(book_id=book.id, user_id=current_user.id).first()
            if current_user.role_name == "Пользователь":
                user_collections = Collection.query.filter_by(user_id=current_user.id).order_by(Collection.title).all()
        return render_template("book_show.html", book=book, reviews=reviews, user_review=user_review, user_collections=user_collections)

    @app.route("/books/<int:book_id>/reviews/create/", methods=["GET", "POST"])
    @login_required
    def create_review(book_id: int):
        book = db.get_or_404(Book, book_id)
        if not can("create_review"):
            flash("У вас недостаточно прав для выполнения данного действия", "danger")
            return redirect(url_for("index"))
        existing = Review.query.filter_by(book_id=book.id, user_id=current_user.id).first()
        if existing:
            flash("Вы уже оставляли рецензию на эту книгу", "warning")
            return redirect(url_for("show_book", book_id=book.id))

        errors: dict[str, str] = {}
        rating = request.form.get("rating", "5")
        text = request.form.get("text", "")
        if request.method == "POST":
            try:
                rating_int = int(rating)
            except ValueError:
                rating_int = -1
            if rating_int < 0 or rating_int > 5:
                errors["rating"] = "Выберите оценку от 0 до 5"
            if not text.strip():
                errors["text"] = "Поле не может быть пустым"
            if not errors:
                try:
                    review = Review(book=book, user=current_user, rating=rating_int, text=sanitize_markdown_text(text))
                    db.session.add(review)
                    db.session.commit()
                    flash("Рецензия успешно добавлена", "success")
                    return redirect(url_for("show_book", book_id=book.id))
                except Exception:
                    db.session.rollback()
                    flash("При сохранении рецензии возникла ошибка", "danger")
        return render_template("review_form.html", book=book, errors=errors, rating=rating, text=text)

    @app.route("/collections/")
    @role_required("Пользователь")
    def collections_index():
        collections = Collection.query.filter_by(user_id=current_user.id).order_by(Collection.created_at.desc()).all()
        return render_template("collections_index.html", collections=collections)

    @app.route("/collections/create/", methods=["POST"])
    @role_required("Пользователь")
    def create_collection():
        title = (request.form.get("title") or "").strip()
        if not title:
            flash("Название подборки не может быть пустым", "danger")
            return redirect(url_for("collections_index"))
        try:
            collection = Collection(title=title, user=current_user)
            db.session.add(collection)
            db.session.commit()
            flash("Подборка успешно добавлена", "success")
        except Exception:
            db.session.rollback()
            flash("При добавлении подборки возникла ошибка. Возможно, такая подборка уже существует.", "danger")
        return redirect(url_for("collections_index"))

    @app.route("/collections/<int:collection_id>/")
    @role_required("Пользователь")
    def show_collection(collection_id: int):
        collection = db.get_or_404(Collection, collection_id)
        if collection.user_id != current_user.id:
            flash("У вас недостаточно прав для выполнения данного действия", "danger")
            return redirect(url_for("index"))
        return render_template("collection_show.html", collection=collection)

    @app.route("/books/<int:book_id>/collections/add/", methods=["POST"])
    @role_required("Пользователь")
    def add_book_to_collection(book_id: int):
        book = db.get_or_404(Book, book_id)
        collection_id = request.form.get("collection_id", type=int)
        collection = Collection.query.filter_by(id=collection_id, user_id=current_user.id).first()
        if not collection:
            flash("Выберите корректную подборку", "danger")
            return redirect(url_for("show_book", book_id=book.id))
        if book not in collection.books:
            collection.books.append(book)
            db.session.commit()
            flash("Книга успешно добавлена в подборку", "success")
        else:
            flash("Книга уже есть в выбранной подборке", "warning")
        return redirect(url_for("show_book", book_id=book.id))


def seed_data(app: Flask) -> None:
    if Role.query.count() == 0:
        roles = [
            Role(name="Администратор", description="Полный доступ к системе"),
            Role(name="Модератор", description="Редактирование книг и модерация контента"),
            Role(name="Пользователь", description="Может оставлять рецензии и создавать подборки"),
        ]
        db.session.add_all(roles)
        db.session.flush()
        users_data = [
            ("admin", "Admin123", "Админов", "Админ", "Админович", "Администратор"),
            ("moder", "Moder123", "Модеров", "Модер", "Модерович", "Модератор"),
            ("user", "User12345", "Пользов", "Павел", "Петрович", "Пользователь"),
        ]
        for login, password, last_name, first_name, middle_name, role_name in users_data:
            role = Role.query.filter_by(name=role_name).first()
            user = User(login=login, last_name=last_name, first_name=first_name, middle_name=middle_name, role=role)
            user.set_password(password)
            db.session.add(user)
        db.session.commit()

    if Genre.query.count() == 0:
        db.session.add_all([
            Genre(name="Программирование"),
            Genre(name="Фантастика"),
            Genre(name="Научная литература"),
            Genre(name="Классика"),
            Genre(name="История"),
        ])
        db.session.commit()

    if Book.query.count() == 0:
        programming = Genre.query.filter_by(name="Программирование").first()
        science = Genre.query.filter_by(name="Научная литература").first()
        fiction = Genre.query.filter_by(name="Фантастика").first()
        books = [
            Book(title="Flask на практике", description="Книга о разработке веб-приложений на **Flask**.", year=2024, publisher="Учебное издательство", author="Иван Петров", pages=320, genres=[programming, science]),
            Book(title="Путешествие к звёздам", description="Фантастический роман о далёкой экспедиции.", year=2022, publisher="Космос", author="Анна Соколова", pages=280, genres=[fiction]),
        ]
        db.session.add_all(books)
        db.session.flush()
        for book in books:
            create_placeholder_cover(book, app.config["UPLOAD_FOLDER"])
        user = User.query.filter_by(login="user").first()
        if user:
            db.session.add(Review(book=books[0], user=user, rating=5, text="Отличная книга для старта."))
        db.session.commit()


def create_placeholder_cover(book: Book, upload_folder: str) -> None:
    svg = f"""<svg xmlns='http://www.w3.org/2000/svg' width='320' height='460'>
<rect width='100%' height='100%' fill='#1f2937'/>
<text x='50%' y='42%' fill='#ffffff' text-anchor='middle' font-size='24' font-family='Arial'>Электронная</text>
<text x='50%' y='50%' fill='#ffffff' text-anchor='middle' font-size='24' font-family='Arial'>библиотека</text>
<text x='50%' y='62%' fill='#d1d5db' text-anchor='middle' font-size='18' font-family='Arial'>{book.title[:22]}</text>
</svg>""".encode("utf-8")
    md5_hash = hashlib.md5(svg).hexdigest()
    cover = Cover(filename="placeholder.svg", mime_type="image/svg+xml", md5_hash=md5_hash, book=book)
    db.session.add(cover)
    db.session.flush()
    filename = f"{cover.id}.svg"
    cover.filename = filename
    Path(upload_folder).mkdir(parents=True, exist_ok=True)
    with open(Path(upload_folder) / filename, "wb") as f:
        f.write(svg)


app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
