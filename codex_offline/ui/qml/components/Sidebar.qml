import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import CodexOffline

// Project folder, its chats and its files.
Rectangle {
    id: side
    readonly property var s: Backend.state
    signal pickFolder()
    signal talk()
    signal settings()
    signal openFile(string path)
    color: Theme.sidebar

    component Heading: Text {
        color: Theme.muted
        font.bold: true
        font.pixelSize: 11
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 12
        spacing: 8

        Text { text: "Codex AI Offline"; color: Theme.text; font.bold: true; font.pixelSize: Theme.sectionSize }
        AppButton {
            Layout.fillWidth: true
            kind: "neutral"
            label: side.s.project_name || "เลือกโฟลเดอร์โปรเจกต์"
            enabled: !side.s.busy
            opacity: side.s.talk ? 0.7 : 1
            onClicked: side.s.talk && side.s.project_name ? Backend.openProject() : side.pickFolder()
            ToolTip.visible: hovered && !!side.s.project_name
            ToolTip.delay: 500
            ToolTip.text: side.s.talk ? "กลับไปที่โปรเจกต์" : side.s.workspace + "\nกดเพื่อเปลี่ยนโฟลเดอร์"
        }
        AppButton {
            objectName: "talkButton"
            Layout.fillWidth: true
            kind: side.s.talk ? "primary" : "neutral"
            label: "แชททั่วไป"
            enabled: !side.s.busy
            onClicked: side.talk()
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: 6
            Heading { text: "แชท"; Layout.fillWidth: true }
            AppButton { implicitHeight: 26; kind: "ghost"; label: "+ แชทใหม่"; font.pixelSize: Theme.smallSize
                        enabled: !side.s.busy && !!side.s.workspace; onClicked: Backend.newChat() }
        }
        ListView {
            Layout.fillWidth: true
            Layout.fillHeight: side.s.talk
            Layout.preferredHeight: Math.min(contentHeight, side.height * 0.28)
            clip: true
            model: Backend.sessions
            ScrollBar.vertical: ScrollBar {}
            delegate: Rectangle {
                id: chat
                required property string id
                required property string title
                property bool sure: false
                width: ListView.view.width
                height: 30
                radius: 6
                color: id === side.s.session ? Theme.surfaceHover : over.hovered ? Theme.surfaceAlt : "transparent"
                HoverHandler { id: over; onHoveredChanged: if (!hovered) chat.sure = false }
                TapHandler { onTapped: Backend.openSession(chat.id) }
                Text {
                    x: 8
                    width: parent.width - 16 - (remove.visible ? remove.width : 0)
                    height: parent.height
                    text: chat.title
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    verticalAlignment: Text.AlignVCenter
                    color: Theme.text
                }
                AppButton {
                    id: remove
                    visible: over.hovered && !side.s.busy
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    implicitWidth: contentItem.implicitWidth + 16
                    implicitHeight: 24
                    font.pixelSize: Theme.smallSize
                    kind: chat.sure ? "danger" : "ghost"
                    label: chat.sure ? "ลบถาวร" : "ลบ"
                    onClicked: if (chat.sure) Backend.deleteSession(chat.id); else chat.sure = true
                }
            }
        }

        RowLayout {
            visible: !side.s.talk
            Layout.fillWidth: true
            Layout.topMargin: 6
            Heading { text: "ไฟล์"; Layout.fillWidth: true }
            AppButton { implicitHeight: 26; kind: "ghost"; label: "รีเฟรช"; font.pixelSize: Theme.smallSize
                        enabled: !!side.s.workspace; onClicked: Backend.refreshFiles() }
        }
        ListView {
            objectName: "fileList"
            visible: !side.s.talk
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            model: Backend.files
            ScrollBar.vertical: ScrollBar {}
            delegate: Rectangle {
                id: file
                required property string name
                required property string path
                required property int depth
                required property bool folder
                required property bool open
                width: ListView.view.width
                height: 26
                radius: 6
                color: path === side.s.file ? Theme.surfaceHover : hover.hovered ? Theme.surfaceAlt : "transparent"
                HoverHandler { id: hover }
                TapHandler { onTapped: file.folder ? Backend.toggleFolder(file.path) : side.openFile(file.path) }
                Text {
                    x: 6 + file.depth * 14
                    width: parent.width - x - 6
                    height: parent.height
                    text: (file.folder ? (file.open ? "▾ " : "▸ ") : "   ") + file.name
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    verticalAlignment: Text.AlignVCenter
                    color: file.folder ? Theme.text : "#C4CCD8"
                }
            }
        }

        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.border }
        RowLayout {
            Layout.fillWidth: true
            Text {
                objectName: "sidebarVersion"
                Layout.fillWidth: true
                text: "v" + side.s.version + (side.s.update === "new" ? "  มีรุ่นใหม่" : "")
                color: side.s.update === "new" ? Theme.styleForeground("success") : Theme.muted
                font.pixelSize: Theme.smallSize
                elide: Text.ElideRight
            }
            AppButton { objectName: "settingsButton"; implicitHeight: 30; kind: side.s.update === "new" ? "success" : "neutral"; label: "ตั้งค่า"; onClicked: side.settings() }
        }
    }
}
