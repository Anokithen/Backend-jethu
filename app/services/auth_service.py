from werkzeug.security import check_password_hash, generate_password_hash
from datetime import datetime, timezone

from app.extensions import db
from app.models.user import User


def register_customer(name, email, phone, password):
    user = User(
        name=name,
        email=email,
        phone=phone,
        password_hash=generate_password_hash(password),
        role="customer",
        is_verified=True,
        verified_at=datetime.now(timezone.utc),
    )
    db.session.add(user)
    db.session.commit()
    return user


def authenticate(email, password):
    user = User.query.filter_by(email=email).first()
    if user is None or not check_password_hash(user.password_hash, password):
        return None
    return user


def set_password(user, password):
    user.password_hash = generate_password_hash(password)
    user.token_version += 1


def find_user(user_id):
    return db.session.get(User, user_id)
