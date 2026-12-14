"""Start-up helper: load the QML window with the backend. Shared by zmk_editor.py and the smoke test."""

from pathlib import Path

from PySide6.QtCore import QObject, QUrl
from PySide6.QtQml import QQmlComponent, QQmlEngine

QML_DIR = Path(__file__).resolve().parents[1] / "qml"
MAIN_QML = QML_DIR / "Main.qml"


def load_window(engine: QQmlEngine, backend: QObject) -> QObject:
    """Create the editor window. The backend is the required property "backend" of Main.qml.

    Raises RuntimeError with the QML errors when the file does not load.
    """
    component = QQmlComponent(engine, QUrl.fromLocalFile(str(MAIN_QML)))
    if component.isError():
        raise RuntimeError("; ".join(error.toString() for error in component.errors()))
    root = component.createWithInitialProperties({"backend": backend}, engine.rootContext())
    if root is None:
        raise RuntimeError("; ".join(error.toString() for error in component.errors()) or "no window")
    # A component deletes the objects it created when it is destroyed. The window keeps it alive.
    component.setParent(root)
    QQmlEngine.setObjectOwnership(root, QQmlEngine.ObjectOwnership.CppOwnership)
    return root
