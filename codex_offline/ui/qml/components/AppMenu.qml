import QtQuick
import QtQuick.Controls.Basic
import CodexOffline

// The menu of the right mouse button in the colours of the app. Filled with AppMenuItem.
Menu {
    id: menu
    implicitWidth: Theme.px(230)
    padding: Theme.px(4)
    margins: Theme.px(8)
    background: Rectangle { color: Theme.surfaceAlt; border.color: Theme.border; radius: Theme.px(8) }
}
