"""Start-up helpers: the Qt application and the QML window. Shared by zmk_editor.py and the tests."""

from pathlib import Path

from PySide6.QtCore import QLibraryInfo, QObject, QUrl
from PySide6.QtGui import QIcon
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication

QML_DIR = Path(__file__).resolve().parents[1] / "qml"
MAIN_QML = QML_DIR / "Main.qml"
KDE_STYLE = "org.kde.desktop"  # the Plasma style: Breeze colors and KDE widgets
FALLBACK_STYLE = "Fusion"
WINDOW_ICON = "input-keyboard"


def style_name() -> str:
    """The Quick Controls style: org.kde.desktop when its QML module is installed, else Fusion."""
    qml_root = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.QmlImportsPath))
    return KDE_STYLE if (qml_root / "org" / "kde" / "desktop").is_dir() else FALLBACK_STYLE


def create_application(argv: list[str]) -> QApplication:
    """The Qt application, with the style and the window icon. The KDE style needs QApplication (widgets).

    Call this before the QML engine is made: the style applies to the windows that the engine creates.
    """
    app = QApplication.instance() or QApplication(argv)
    if not isinstance(app, QApplication):
        raise RuntimeError("the editor needs a QApplication, not a QGuiApplication")
    QQuickStyle.setStyle(style_name())
    app.setWindowIcon(QIcon.fromTheme(WINDOW_ICON))
    return app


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
