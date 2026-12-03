import json

from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.store_setting import StoreSetting

HERO_IMAGE_KEY = "homepage_everyday_edit_image"
HERO_IMAGES_KEY = "homepage_everyday_edit_images"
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


def get_hero_images():
    setting = db.session.get(StoreSetting, HERO_IMAGES_KEY)
    if setting:
        return json.loads(setting.value)
    legacy = db.session.get(StoreSetting, HERO_IMAGE_KEY)
    return [legacy.value] if legacy else []


def _current_images():
    setting = _setting(HERO_IMAGES_KEY)
    if setting:
        return json.loads(setting.value)
    legacy = _setting(HERO_IMAGE_KEY)
    return [legacy.value] if legacy else []


def _set_setting(key, value):
    setting = _setting(key)
    if value is None:
        if setting is not None:
            db.session.delete(setting)
    elif setting is None:
        db.session.add(StoreSetting(key=key, value=value))
    else:
        setting.value = value


def _set_images(image_urls):
    _set_setting(HERO_IMAGES_KEY, json.dumps(image_urls) if image_urls else None)
    # Keep the first image readable by older storefront clients.
    _set_setting(HERO_IMAGE_KEY, image_urls[0] if image_urls else None)


def _snapshot_images(saved, previous=False):
    list_key = "previous_image_urls" if previous else "image_urls"
    legacy_key = "previous_image_url" if previous else "image_url"
    return saved.get(list_key, [saved[legacy_key]] if saved.get(legacy_key) else [])


def _setting(key):
    # Locking reads see the latest committed value on MySQL's repeatable-read
    # isolation, including when authorization already opened the transaction.
    return db.session.execute(
        db.select(StoreSetting).where(StoreSetting.key == key)
        .with_for_update().execution_options(populate_existing=True)
    ).scalar_one_or_none()


def save_hero_images(image_urls, operation_id):
    lock = _lock_hero_image()
    change = _setting(CHANGE_PREFIX + operation_id)
    if change is not None:
        saved = json.loads(change.value)
        if saved["cancelled"]:
            raise HeroImageChangeConflict("This image change was cancelled. Choose an image again to publish it.")
        if _snapshot_images(saved) != image_urls or lock.value != operation_id:
            raise HeroImageChangeConflict("This image change has been superseded. Choose an image again to publish it.")
        db.session.commit()
        return image_urls

    change = StoreSetting(key=CHANGE_PREFIX + operation_id, value=json.dumps({
        "cancelled": False,
        "image_urls": image_urls,
        "previous_image_urls": _current_images(),
        "previous_operation_id": lock.value,
    }))
    db.session.add(change)
    _set_images(image_urls)
    lock.value = operation_id
    db.session.commit()
    return image_urls


def cancel_hero_images(operation_id):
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
                previous_urls = _snapshot_images(saved, previous=True)
                previous_id = saved["previous_operation_id"]
                # Do not resurrect an older change that was also cancelled.
                while previous_id:
                    previous = _setting(CHANGE_PREFIX + previous_id)
                    if previous is None:
                        break
                    previous_change = json.loads(previous.value)
                    if not previous_change["cancelled"]:
                        break
                    previous_urls = _snapshot_images(previous_change, previous=True)
                    previous_id = previous_change["previous_operation_id"]
                _set_images(previous_urls)
                lock.value = previous_id
    db.session.flush()
    image_urls = _current_images()
    db.session.commit()
    return image_urls
