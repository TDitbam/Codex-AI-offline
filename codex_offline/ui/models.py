"""List model for QML views, based on Streamer Suite's gui/qt/models.py."""
from PySide6.QtCore import Property, QAbstractListModel, QByteArray, QModelIndex, Qt, Signal


class RowsModel(QAbstractListModel):
    """Rows of dicts. Adding or changing a row leaves the other delegates alone."""

    countChanged = Signal()

    def __init__(self, roles, parent=None):
        super().__init__(parent)
        self._roles = {Qt.ItemDataRole.UserRole + 1 + i: name for i, name in enumerate(roles)}
        self.rows = []

    def roleNames(self):
        return {role: QByteArray(name.encode()) for role, name in self._roles.items()}

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.rows):
            return None
        return self.rows[index.row()].get(self._roles.get(role))

    def set_rows(self, rows):
        if rows == self.rows:
            return
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()
        self.countChanged.emit()

    def append(self, row):
        self.beginInsertRows(QModelIndex(), len(self.rows), len(self.rows))
        self.rows.append(row)
        self.endInsertRows()
        self.countChanged.emit()

    def change(self, number, **values):
        self.rows[number].update(values)
        index = self.index(number)
        self.dataChanged.emit(index, index, [role for role, name in self._roles.items() if name in values])

    def _count(self):
        return len(self.rows)

    count = Property(int, _count, notify=countChanged)
