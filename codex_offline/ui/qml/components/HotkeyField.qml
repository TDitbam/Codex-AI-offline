import QtQuick
import QtQuick.Layouts
import CodexOffline

// From Streamer Suite. Click, then press the keys. Esc stops without a change.
RowLayout {
    id: field
    property string action: ""
    property string hotkey: ""
    property string error: ""
    property bool refused: false
    readonly property bool capturing: box.activeFocus && box.Window.active
    spacing: Theme.px(6)

    // The keys in use now must reach this field instead of doing their work.
    onCapturingChanged: Backend.setCapturing(capturing)
    Component.onDestruction: if (capturing) Backend.setCapturing(false)

    Rectangle {
        id: box
        objectName: "key_" + field.action
        Layout.fillWidth: true
        implicitHeight: Theme.px(32)
        radius: Theme.px(8)
        color: Theme.input
        border.color: field.capturing ? Theme.accent : field.refused ? Theme.danger : Theme.border
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: "คีย์ลัด " + field.hotkey
        Text {
            anchors.fill: parent
            anchors.leftMargin: Theme.px(10)
            anchors.rightMargin: Theme.px(6)
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
            text: field.capturing ? "กดคีย์เลย (Esc ยกเลิก)" : field.hotkey || "คลิกแล้วกดคีย์"
            color: field.hotkey && !field.capturing ? Theme.text : Theme.muted
            font.pixelSize: Theme.bodySize
        }
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: box.forceActiveFocus() }
        Keys.onShortcutOverride: function(event) { event.accepted = true }
        Keys.onPressed: function(event) {
            event.accepted = true
            if (event.isAutoRepeat)
                return
            if (event.key === Qt.Key_Escape && event.modifiers === Qt.NoModifier) {
                box.focus = false
                return
            }
            var result = Backend.readKeys(event.key, event.modifiers, event.nativeScanCode)
            field.error = result.error
            if (result.hotkey) {
                box.focus = false
                field.error = Backend.setKey(field.action, result.hotkey)
            }
        }
    }
    AppButton { visible: field.hotkey !== ""; implicitHeight: Theme.px(32); implicitWidth: Theme.px(52); kind: "ghost"; label: "ลบ"; onClicked: field.error = Backend.setKey(field.action, "") }
}
