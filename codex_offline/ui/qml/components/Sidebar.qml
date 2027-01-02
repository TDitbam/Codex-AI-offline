import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import CodexOffline

// The three modes, the project, its chats and its files.
Rectangle {
    id: side
    readonly property var s: Backend.state
    readonly property bool talk: s.mode === "chat"
    signal pickFolder()
    signal mode(string name)
    signal settings()
    signal openFile(string path)
    color: Theme.sidebar

    component Heading: Text {
        color: Theme.muted
        font.bold: true
        font.pixelSize: Theme.px(11)
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.px(12)
        spacing: Theme.px(8)

        Text { text: "Codex AI Offline"; color: Theme.text; font.bold: true; font.pixelSize: Theme.sectionSize }
        Repeater {
            model: [{ key: "chat", label: "แชทปกติ", about: "ถาม คุย คิดงาน ไม่แตะไฟล์" },
                    { key: "code", label: "เขียนโค้ด", about: "สั่งทีละงาน แล้วดูมันทำ" },
                    { key: "night", label: "เขียนโค้ด 24 ชม.", about: "สั่งเป็นชุดแล้วทิ้งไว้" }]
            delegate: AppButton {
                required property var modelData
                objectName: "mode_" + modelData.key
                Layout.fillWidth: true
                kind: side.s.mode === modelData.key ? "primary" : "neutral"
                label: modelData.label
                enabled: !side.s.busy
                onClicked: side.mode(modelData.key)
                ToolTip.visible: hovered
                ToolTip.delay: 500
                ToolTip.text: modelData.about
            }
        }
        Heading { visible: !side.talk; text: "โปรเจกต์"; Layout.topMargin: Theme.px(6) }
        AppButton {
            objectName: "folderButton"
            visible: !side.talk
            Layout.fillWidth: true
            kind: side.s.workspace ? "ghost" : "primary"
            label: side.s.workspace ? side.s.project_name : "เลือกโฟลเดอร์"
            enabled: !side.s.busy
            onClicked: side.pickFolder()
            ToolTip.visible: hovered && !!side.s.workspace
            ToolTip.delay: 500
            ToolTip.text: side.s.workspace + "\nกดเพื่อเปลี่ยนโฟลเดอร์"
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: Theme.px(6)
            Heading { text: "แชท"; Layout.fillWidth: true }
            AppButton { implicitHeight: Theme.px(26); kind: "ghost"; label: "+ แชทใหม่"; font.pixelSize: Theme.smallSize
                        enabled: !side.s.busy && !!side.s.workspace; onClicked: Backend.newChat() }
        }
        ListView {
            Layout.fillWidth: true
            Layout.fillHeight: side.talk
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
                height: Theme.px(30)
                radius: Theme.px(6)
                color: id === side.s.session ? Theme.surfaceHover : over.hovered ? Theme.surfaceAlt : "transparent"
                HoverHandler { id: over; onHoveredChanged: if (!hovered) chat.sure = false }
                TapHandler { onTapped: Backend.openSession(chat.id) }
                ContextMenu.menu: AppMenu {
                    objectName: "chatMenu"
                    AppMenuItem { text: "เปิดแชทนี้"; enabled: !side.s.busy; onTriggered: Backend.openSession(chat.id) }
                    AppMenuItem { text: "คัดลอกชื่อแชท"; onTriggered: Backend.copy(chat.title) }
                    AppMenuItem { text: "ลบถาวร"; danger: true; enabled: !side.s.busy || chat.id !== side.s.session; onTriggered: Backend.deleteSession(chat.id) }
                }
                Text {
                    x: Theme.px(8)
                    width: parent.width - Theme.px(16) - (remove.visible ? remove.width : 0)
                    height: parent.height
                    text: chat.title
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    verticalAlignment: Text.AlignVCenter
                    color: Theme.text
                }
                AppButton {
                    id: remove
                    objectName: "deleteChat"
                    visible: !side.s.busy || chat.id !== side.s.session     // not the one the AI writes in
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    implicitWidth: contentItem.implicitWidth + Theme.px(16)
                    implicitHeight: Theme.px(24)
                    font.pixelSize: Theme.smallSize
                    kind: chat.sure ? "danger" : "ghost"
                    label: chat.sure ? "ลบถาวร" : "ลบ"
                    opacity: over.hovered || chat.sure ? 1 : 0.6
                    Accessible.name: label + " " + chat.title
                    onClicked: if (chat.sure) Backend.deleteSession(chat.id); else chat.sure = true
                }
            }
        }

        RowLayout {
            visible: !side.talk
            Layout.fillWidth: true
            Layout.topMargin: Theme.px(6)
            Heading { text: "ไฟล์"; Layout.fillWidth: true }
            AppButton { implicitHeight: Theme.px(26); kind: "ghost"; label: "รีเฟรช"; font.pixelSize: Theme.smallSize
                        enabled: !!side.s.workspace; onClicked: Backend.refreshFiles() }
        }
        ListView {
            objectName: "fileList"
            visible: !side.talk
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
                height: Theme.px(26)
                radius: Theme.px(6)
                color: path === side.s.file ? Theme.surfaceHover : hover.hovered ? Theme.surfaceAlt : "transparent"
                HoverHandler { id: hover }
                TapHandler { onTapped: file.folder ? Backend.toggleFolder(file.path) : side.openFile(file.path) }
                ContextMenu.menu: AppMenu {
                    objectName: "fileMenu"
                    AppMenuItem { text: !file.folder ? "เปิดไฟล์" : file.open ? "พับโฟลเดอร์" : "กางโฟลเดอร์"; onTriggered: file.folder ? Backend.toggleFolder(file.path) : side.openFile(file.path) }
                    AppMenuItem { text: "แสดงใน File Explorer"; onTriggered: Backend.showInExplorer(file.path) }
                    AppMenuItem { text: "คัดลอกที่อยู่เต็ม"; onTriggered: Backend.copyPath(file.path) }
                    AppMenuItem { text: "คัดลอกชื่อในโปรเจกต์"; onTriggered: Backend.copy(file.path) }
                }
                Text {
                    x: Theme.px(6) + file.depth * Theme.px(14)
                    width: parent.width - x - Theme.px(6)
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
            AppButton { objectName: "settingsButton"; implicitHeight: Theme.px(30); kind: side.s.update === "new" ? "success" : "neutral"; label: "ตั้งค่า"; onClicked: side.settings() }
        }
    }
}
