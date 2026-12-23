"""Single-process dev/debug entry point: Django backend + prebuilt React UI.

Django serves the API (/rule_engine/...) and the UI from
UI/my-react-flow-app/dist on one port, in this one process, so a debugger
attached to this script (F5 in VS Code) hits breakpoints in view code.

Usage:  python run_dev.py [host:port]      (default 127.0.0.1:8000)
Env:    DJANGO_HOST, DJANGO_PORT, FRONTEND_DIR (override dist folder)
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.chdir(HERE)
sys.path.insert(0, str(HERE))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "automation.settings")

try:
    import django
    from django.core.management import call_command
except ImportError:
    sys.exit(
        f"Django is not installed for {sys.executable}.\n"
        "Select the right interpreter (Ctrl+Shift+P > Python: Select Interpreter) or run:\n"
        f'  "{sys.executable}" -m pip install -r requirements.txt'
    )

django.setup()
from django.conf import settings  # noqa: E402

addr = sys.argv[1] if len(sys.argv) > 1 else (
    f"{os.environ.get('DJANGO_HOST', '127.0.0.1')}:{os.environ.get('DJANGO_PORT', '8000')}"
)

dist = Path(settings.REACT_BUILD_DIR)
if not (dist / "index.html").is_file():
    print(f"WARNING: no UI build at {dist} - run build-ui.bat. API will still work.")
else:
    print(f"UI served from {dist}")

call_command("migrate", interactive=False, verbosity=1)

# --noreload: the autoreloader would run Django in a child process the
# debugger is not attached to, so breakpoints would never hit.
call_command("runserver", addr, use_reloader=False, use_threading=True)
