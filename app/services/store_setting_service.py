import json

from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.store_setting import StoreSetting

HERO_IMAGE_KEY = "homepage_everyday_edit_image"
HERO_REQUEST_KEY = "homepage_everyday_edit_request"
CHANGE_PREFIX = "homepage_image_change:"


class HeroImageChangeConflict(Exception):
    pass


def _lock_hero_image():
    # A persistent row serializes publish/cancel across Gunicorn workers, even
    # when no custom homepage image has been saved yet.
    if db.session.get(StoreSetting, HERO_REQUEST_KEY) is None:
        db.session.add(StoreSetting(key=HERO_REQUEST_KEY, value=""))
        try:
            db.session.flush()
        except IntegrityError:
            db.session.rollback()  # Another request created the lock first.
    return db.session.execute(
        db.select(StoreSetting).where(StoreSetting.key == HERO_REQUEST_KEY)
        .with_for_update().execution_options(populate_existing=True)
    ).scalar_one()


def _current_image():
    setting = _setting(HERO_IMAGE_KEY)
    return setting.value if setting else None


def _set_image(image_url):
    setting = _setting(HERO_IMAGE_KEY)
    if image_url is None:
        if setting is not None:
            db.session.delete(setting)
    elif setting is None:
        db.session.add(StoreSetting(key=HERO_IMAGE_KEY, value=image_url))
    else:
        setting.value = image_url


def _setting(key):
    # Locking reads see the latest committed value on MySQL's repeatable-read
    # isolation, including when authorization already opened the transaction.
    return db.session.execute(
        db.select(StoreSetting).where(StoreSetting.key == key)
        .with_for_update().execution_options(populate_existing=True)
    ).scalar_one_or_none()


def save_hero_image(image_url, operation_id):
    lock = _lock_hero_image()
    change = _setting(CHANGE_PREFIX + operation_id)
    if change is not None:
        saved = json.loads(change.value)
        if saved["cancelled"]:
            raise HeroImageChangeConflict("This image change was cancelled. Choose an image again to publish it.")
        if saved["image_url"] != image_url or lock.value != operation_id:
            raise HeroImageChangeConflict("This image change has been superseded. Choose an image again to publish it.")
        db.session.commit()
        return image_url

    change = StoreSetting(key=CHANGE_PREFIX + operation_id, value=json.dumps({
        "cancelled": False,
        "image_url": image_url,
        "previous_image_url": _current_image(),
        "previous_operation_id": lock.value,
    }))
    db.session.add(change)
    _set_image(image_url)
    lock.value = operation_id
    db.session.commit()
    return image_url


def cancel_hero_image(operation_id):
    lock = _lock_hero_image()
    change = _setting(CHANGE_PREFIX + operation_id)
    if change is None:
        # Keep a tombstone so a delayed publish cannot apply after cancellation.
        db.session.add(StoreSetting(
            key=CHANGE_PREFIX + operation_id, value=json.dumps({"cancelled": True}),
        ))
    else:
        saved = json.loads(change.value)
        if not saved["cancelled"]:
            saved["cancelled"] = True
            change.value = json.dumps(saved)
            if lock.value == operation_id:
                previous_url = saved["previous_image_url"]
                previous_id = saved["previous_operation_id"]
                # Do not resurrect an older change that was also cancelled.
                while previous_id:
                    previous = _setting(CHANGE_PREFIX + previous_id)
                    if previous is None:
                        break
                    previous_change = json.loads(previous.value)
                    if not previous_change["cancelled"]:
                        break
                    previous_url = previous_change["previous_image_url"]
                    previous_id = previous_change["previous_operation_id"]
                _set_image(previous_url)
                lock.value = previous_id
    db.session.flush()
    image_url = _current_image()
    db.session.commit()
    return image_url
