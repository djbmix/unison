import sys

from PySide6.QtWidgets import QApplication

from unison.ui import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Unison")
    app.setOrganizationName("Unison")
    app.setStyle("Fusion")
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
