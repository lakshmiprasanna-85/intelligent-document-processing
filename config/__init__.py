try:
    from .celery import app as celery_app
except ImportError:  # Celery is optional; the app runs inline without it.
    celery_app = None
else:
    __all__ = ("celery_app",)

__version__ = "1.0.0"
