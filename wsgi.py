"""Production only. Start behind the supplied HTTPS proxy."""
import os
if os.environ.get("NEWSGUARD_PRODUCTION") != "1":
    raise RuntimeError("Production mode is required.")
from app import app

if not app.config["PRODUCTION"] or app.debug or app.testing:
    raise RuntimeError("Refusing unsafe runtime settings.")
