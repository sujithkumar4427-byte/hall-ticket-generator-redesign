import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "change-this-secret-key-in-production")
    SQLALCHEMY_DATABASE_URI = "sqlite:///" + os.path.join(BASE_DIR, "hall_tickets.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads", "photos")
    TICKET_FOLDER = os.path.join(BASE_DIR, "generated", "tickets")
    QR_FOLDER = os.path.join(BASE_DIR, "generated", "qrcodes")

    ALLOWED_PHOTO_EXT = {"png", "jpg", "jpeg"}
    ALLOWED_IMPORT_EXT = {"csv", "xlsx", "xls"}

    MAX_CONTENT_LENGTH = 20 * 1024 * 1024  # 20 MB uploads

    # Institution branding — customize these
    INSTITUTION_NAME = "ABC Institute of Technology"
    INSTITUTION_ADDRESS = "123 Education Lane, City - 000001"

    # Email (SMTP) settings — set these as environment variables before running.
    # Example for Gmail: MAIL_SERVER=smtp.gmail.com, MAIL_PORT=587, MAIL_USE_TLS=true,
    # MAIL_USERNAME=you@gmail.com, MAIL_PASSWORD=<app password, not your normal password>
    MAIL_SERVER = os.environ.get("MAIL_SERVER", "")
    MAIL_PORT = int(os.environ.get("MAIL_PORT", 587))
    MAIL_USE_TLS = os.environ.get("MAIL_USE_TLS", "true").lower() == "true"
    MAIL_USERNAME = os.environ.get("MAIL_USERNAME", "")
    MAIL_PASSWORD = os.environ.get("MAIL_PASSWORD", "")
    MAIL_DEFAULT_SENDER = os.environ.get("MAIL_DEFAULT_SENDER", MAIL_USERNAME)
