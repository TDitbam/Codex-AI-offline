import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import CodexOffline

// The AI waits here until the user has seen the change or command and answered.
Rectangle {
    id: card
    readonly property var request: Backend.state.permission
    readonly property bool command: !!request && request.kind !== "edit"
    readonly property bool tool: !!request && request.kind === "tool"
    visible: !!request
    color: Theme.surface
    radius: Theme.radius
    border.width: 2
    border.color: Theme.warning
    implicitHeight: layout.implicitHeight + 24

    ColumnLayout {
        id: layout
        x: 14; y: 12
        width: parent.width - 28
        spacing: 8
        Text {
            text: "AI ขออนุญาต: " + (card.request ? card.request.title : "")
            color: Theme.warning
            font.bold: true
            font.pixelSize: Theme.boldSize
        }
        ScrollView {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(target.implicitHeight + 4, 130)
            TextArea {
                id: target
                objectName: "permissionTarget"
                padding: 0
                text: card.request ? card.request.target : ""
                textFormat: TextEdit.PlainText
                readOnly: true
                wrapMode: TextEdit.Wrap
                color: Theme.text
                font.family: Theme.monoFamily
                font.pixelSize: Theme.boldSize
                background: null
            }
        }
        Text {
            visible: card.command
            Layout.fillWidth: true
            text: card.tool ? "ข้อมูลข้างบนจะถูกส่งให้โปรแกรมอื่น ซึ่งอาจใช้เน็ตหรือแก้ข้อมูลได้ อ่านก่อนอนุญาต" : (Backend.state.is_admin ? "คำสั่งนี้จะรันด้วยสิทธิ์ admin แก้ไฟล์ระบบและการตั้งค่า Windows ได้ " : "")
                  + "คำสั่งทำได้ทุกอย่างในเครื่อง รวมถึงนอกโฟลเดอร์โปรเจกต์ และย้อนกลับไม่ได้ อ่านก่อนอนุญาต"
            color: Backend.state.is_admin ? Theme.warning : Theme.muted
            wrapMode: Text.Wrap
            font.pixelSize: Theme.smallSize
        }
        Rectangle {
            visible: !card.command
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(diff.contentHeight + 12, 280)
            color: Theme.input
            radius: 8
            ListView {
                id: diff
                anchors.fill: parent
                anchors.margins: 6
                clip: true
                model: card.request ? card.request.diff : []
                ScrollBar.vertical: ScrollBar {}
                delegate: Rectangle {
                    required property string modelData
                    required property int index
                    // The first two lines are the file names.
                    readonly property string mark: index < 2 ? "" : modelData.charAt(0)
                    width: ListView.view.width
                    height: label.implicitHeight + 2
                    color: mark === "+" ? "#1D3A29" : mark === "-" ? "#452628" : "transparent"
                    Text {
                        id: label
                        x: 6
                        width: parent.width - 12
                        text: parent.modelData
                        textFormat: Text.PlainText
                        wrapMode: Text.WrapAnywhere
                        color: parent.mark === "@" || parent.index < 2 ? Theme.muted : Theme.text
                        font.family: Theme.monoFamily
                        font.pixelSize: Theme.smallSize
                    }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Item { Layout.fillWidth: true }
            AppButton { objectName: "denyButton"; kind: "neutral"; label: "ไม่อนุญาต"; onClicked: Backend.answer(false) }
            AppButton { objectName: "allowButton"; kind: "success"; label: card.command && !card.tool ? "รันคำสั่ง" : "อนุญาต"; onClicked: Backend.answer(true) }
        }
    }
}
