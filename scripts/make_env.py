"""Create .env from .env.example, replacing placeholder secrets with random values."""

import secrets
from pathlib import Path

root = Path(__file__).resolve().parent.parent
target = root / ".env"
if target.exists():
    raise SystemExit(".env already exists")

text = (root / ".env.example").read_text()
db_password = secrets.token_urlsafe(16)
text = text.replace("JWT_SECRET=change-me", "JWT_SECRET=" + secrets.token_urlsafe(48))
text = text.replace("POSTGRES_PASSWORD=change-me", "POSTGRES_PASSWORD=" + db_password)
text = text.replace(":change-me@", f":{db_password}@")
target.write_text(text)
print(".env created")
