from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler

from webhand.config import data_dir
from webhand.preferences import Preferences


def main() -> None:
    try:
        from PySide6.QtCore import QLockFile
        from PySide6.QtWidgets import QApplication, QMessageBox
    except ImportError:
        sys.exit('The app needs one more package: pip install "webhand[app]"')
    from webhand.app.engine import Engine
    from webhand.app.style import apply_style
    from webhand.app.window import MainWindow

    log = data_dir() / "logs" / "app.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.WARNING, format="%(asctime)s %(name)s %(levelname)s %(message)s",
        handlers=[RotatingFileHandler(log, maxBytes=500_000, backupCount=1, encoding="utf-8")],
    )
    app = QApplication(sys.argv)
    app.setApplicationName("Webhand")
    apply_style(app)
    only_one = QLockFile(str(data_dir() / "app.lock"))
    if not only_one.tryLock(100):
        QMessageBox.information(None, "Webhand", "Webhand is already open.")
        sys.exit(0)
    app.styleHints().colorSchemeChanged.connect(lambda _: apply_style(app))
    engine = Engine(Preferences.load())
    window = MainWindow(engine)
    engine.start()
    window.show()
    window.agent.shown()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
