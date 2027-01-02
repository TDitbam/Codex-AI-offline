import QtQuick
import QtQuick.Controls.Basic
import CodexOffline

// One line of AppMenu. ``danger``: it cannot be undone.
MenuItem {
    id: item
    property bool danger: false
    implicitHeight: visible ? 32 : 0
    height: implicitHeight
    font.family: Theme.fontFamily
    font.pixelSize: Theme.bodySize
    contentItem: Text {
        leftPadding: 8
        rightPadding: 8
        text: item.text
        font: item.font
        color: !item.enabled ? Theme.muted : item.danger && !item.highlighted ? Theme.warning : Theme.text
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    background: Rectangle { radius: 6; color: !item.highlighted ? "transparent" : item.danger ? Theme.danger : Theme.accent }
}
