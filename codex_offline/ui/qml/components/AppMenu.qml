import QtQuick
import QtQuick.Controls.Basic
import CodexOffline

// The menu of the right mouse button in the colours of the app. Filled with AppMenuItem.
Menu {
    id: menu
    implicitWidth: 230
    padding: 4
    margins: 8
    background: Rectangle { color: Theme.surfaceAlt; border.color: Theme.border; radius: 8 }
}
