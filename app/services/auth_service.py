from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db
from app.models.user import User


def register_customer(name, email, password):
    user = User(name=name, email=email, password_hash=generate_password_hash(password), role="customer")
    db.session.add(user)
    db.session.commit()
    return user


def authenticate(email, password):
    user = User.query.filter_by(email=email).first()
    if user is None or not check_password_hash(user.password_hash, password):
        return None
    return user


def find_user(user_id):
    return db.session.get(User, user_id)
