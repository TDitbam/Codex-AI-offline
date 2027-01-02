import QtQuick
import QtQuick.Controls.Basic
import CodexOffline

Rectangle {
    id: block
    property string code
    property string lang
    color: Theme.input
    radius: Theme.px(8)
    border.color: Theme.border
    implicitHeight: Theme.px(30) + area.implicitHeight + Theme.px(10)

    Text {
        x: Theme.px(12); height: Theme.px(30)
        text: block.lang || "code"
        color: Theme.muted
        font.pixelSize: Theme.smallSize
        verticalAlignment: Text.AlignVCenter
    }
    AppButton {
        anchors.right: parent.right
        anchors.rightMargin: Theme.px(4)
        y: Theme.px(3)
        implicitHeight: Theme.px(24)
        kind: "ghost"
        label: copied.running ? "คัดลอกแล้ว" : "คัดลอก"
        font.pixelSize: Theme.smallSize
        onClicked: { Backend.copy(block.code); copied.restart() }
        Timer { id: copied; interval: 1200 }
    }
    ScrollView {
        id: area
        y: Theme.px(30)
        width: parent.width
        implicitHeight: edit.implicitHeight + Theme.px(8)
        contentWidth: edit.implicitWidth + Theme.px(24)
        ScrollBar.vertical.policy: ScrollBar.AlwaysOff
        TextEdit {
            id: edit
            ContextMenu.menu: TextMenu { target: edit; whole: block.code }
            x: Theme.px(12)
            text: block.code
            textFormat: TextEdit.PlainText
            readOnly: true
            selectByMouse: true
            color: Theme.text
            selectionColor: Theme.accentHover
            font.family: Theme.monoFamily
            font.pixelSize: Theme.bodySize
            Component.onCompleted: Backend.highlight(textDocument, block.lang)
        }
    }
}
