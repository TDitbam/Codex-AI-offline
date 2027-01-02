import QtQuick
import QtQuick.Controls.Basic
import CodexOffline

// One line of AppMenu. ``danger``: it cannot be undone.
MenuItem {
    id: item
    property bool danger: false
    implicitHeight: visible ? Theme.px(32) : 0
    height: implicitHeight
    font.family: Theme.fontFamily
    font.pixelSize: Theme.bodySize
    contentItem: Text {
        leftPadding: Theme.px(8)
        rightPadding: Theme.px(8)
        text: item.text
        font: item.font
        color: !item.enabled ? Theme.muted : item.danger && !item.highlighted ? Theme.warning : Theme.text
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    background: Rectangle { radius: Theme.px(6); color: !item.highlighted ? "transparent" : item.danger ? Theme.danger : Theme.accent }
}
