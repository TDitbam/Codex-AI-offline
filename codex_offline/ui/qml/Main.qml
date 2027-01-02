import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import CodexOffline
import "components"

ApplicationWindow {
    id: root
    readonly property var s: Backend.state
    title: (s.mode !== "chat" && s.project_name ? s.project_name + " - " : "") + "Codex AI Offline" + (s.is_admin ? " (Admin)" : "")
    width: Math.min(1360, Screen.desktopAvailableWidth * 0.92)
    height: Math.min(860, Screen.desktopAvailableHeight * 0.92)
    minimumWidth: 720
    minimumHeight: 480
    visible: true
    color: Theme.appBg

    // The user's own size, or one that fits the window: less than in proportion, or a large screen would only show large letters.
    readonly property real fit: Math.pow(Math.min(width / 1360, height / 820), 0.7)
    Binding { target: Theme; property: "scale"; value: root.s.ui_scale > 0 ? root.s.ui_scale / 100 : Math.round(Math.max(0.85, Math.min(root.fit, 2.2)) * 20) / 20 }
    // Too narrow for both: the sidebar comes with a button.
    readonly property bool narrow: width < Theme.px(880)
    property bool sideOpen: false

    // Runs ``action`` now, or after the user gave up the unsaved text in the editor.
    property var pending: null
    function leaveFile(action) {
        if (s.dirty) { pending = action; unsaved.open() } else action()
    }
    readonly property bool talk: s.mode === "chat"
    function send() { if (Backend.send(input.text)) { input.clear(); chat.follow = true } }

    onClosing: function(close) {
        if (Backend.hideInstead()) { close.accepted = false; return }
        if (s.dirty) { close.accepted = false; leaveFile(function() { Backend.closeFile(); root.close() }); return }
        Backend.closed()
    }
    Connections {
        target: Backend
        function onSettingsRequested() { settings.open() }
        function onExitRequested() { root.leaveFile(function() { Backend.closeFile(); root.close() }) }   // unsaved text
    }
    Shortcut { sequences: [StandardKey.Save]; onActivated: editor.save() }
    Shortcut { sequence: "Ctrl+N"; onActivated: Backend.newChat() }
    Shortcut { sequence: "Ctrl+,"; onActivated: settings.open() }

    SettingsPanel { id: settings }

    FileDialog { id: imageDialog; title: "เลือกรูป"; nameFilters: ["รูปภาพ (*.png *.jpg *.jpeg *.bmp *.webp)"]; onAccepted: Backend.attachImage(selectedFile) }
    FolderDialog { id: folderDialog; title: "เลือกโฟลเดอร์โปรเจกต์"; onAccepted: Backend.pickWorkspace(selectedFolder) }

    Dialog {
        id: unsaved
        anchors.centerIn: parent
        modal: true
        padding: Theme.px(20)
        background: Rectangle { color: Theme.surface; radius: Theme.radius; border.color: Theme.border }
        contentItem: ColumnLayout {
            spacing: Theme.px(16)
            Text { text: "ไฟล์ " + root.s.file + " ยังไม่ได้บันทึก"; textFormat: Text.PlainText; color: Theme.text; font.pixelSize: Theme.sectionSize }
            RowLayout {
                spacing: Theme.px(8)
                AppButton { label: "กลับไปแก้ต่อ"; onClicked: { unsaved.close(); Backend.stay() } }
                AppButton { kind: "danger"; label: "ทิ้งที่แก้ไว้"; onClicked: { unsaved.close(); root.pending() } }
            }
        }
    }

    SplitView {
        anchors.fill: parent
        handle: Rectangle { implicitWidth: Theme.px(4); color: SplitHandle.hovered ? Theme.accent : Theme.border }

        Sidebar {
            SplitView.preferredWidth: Theme.px(250)
            SplitView.minimumWidth: Theme.px(180)
            visible: !root.narrow || root.sideOpen
            onSettings: settings.open()
            onMode: function(mode) { root.leaveFile(function() { Backend.setMode(mode); root.sideOpen = false }) }
            onPickFolder: root.leaveFile(function() { folderDialog.open() })
            onOpenFile: function(path) { root.leaveFile(function() { Backend.openFile(path); root.sideOpen = false }) }
        }

        ColumnLayout {
            SplitView.fillWidth: true
            SplitView.minimumWidth: Theme.px(root.narrow ? 340 : 420)
            spacing: 0

            // ----- top bar -----
            Flow {
                Layout.fillWidth: true
                Layout.margins: Theme.px(12)
                spacing: Theme.px(10)
                AppButton { objectName: "sideButton"; visible: root.narrow; implicitWidth: Theme.px(44); kind: root.sideOpen ? "primary" : "neutral"; label: "≡"; onClicked: root.sideOpen = !root.sideOpen; Accessible.name: "เมนู" }
                AppComboBox {
                    width: Theme.px(190)
                    items: root.s.models.length ? root.s.models : [root.s.model || "ไม่มีโมเดล"]
                    currentKey: root.s.model
                    enabled: root.s.models.length > 0 && !root.s.busy
                    onPicked: function(key) { Backend.setSetting("model", key) }
                }
                AppSwitch {
                    height: Theme.controlHeight
                    label: "คิดก่อนตอบ"
                    checked: root.s.think
                    enabled: root.s.can_think && !root.s.busy
                    onToggled: Backend.setSetting("think", checked)
                }
                ImagePanel { visible: root.talk }
                WebPanel {}
                ProjectPanel {
                    visible: !root.talk
                    onOpenRules: root.leaveFile(function() { Backend.openRules() })
                    onOpenLog: root.leaveFile(function() { Backend.openLog() })
                }
                AppButton { objectName: "cloudButton"; kind: "cyan"; label: "Cloud: เปิด"; visible: !root.talk && root.s.cloud; onClicked: settings.open() }
                AppButton { objectName: "freeButton"; kind: "danger"; label: "ไม่จำกัด AI: เปิด"; visible: !root.talk && root.s.free; onClicked: settings.open() }
                AppButton { objectName: "undoButton"; kind: "ghost"; label: "ย้อนงานล่าสุด (" + root.s.undo_count + " ไฟล์)"; visible: !root.talk && root.s.can_undo; enabled: !root.s.busy; onClicked: Backend.undoTask() }
                AppButton { kind: "cyan"; label: "เปิด Ollama"; visible: !root.s.online && (root.talk || !root.s.cloud); onClicked: Backend.startOllama() }
            }
            Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }

            // ----- conversation -----
            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true
                ListView {
                    id: chat
                    objectName: "chatList"
                    property bool follow: true      // stay at the end while text arrives
                    anchors.fill: parent
                    anchors.margins: Theme.px(16)
                    clip: true
                    spacing: Theme.px(12)
                    cacheBuffer: 2000
                    model: Backend.messages
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar { id: bar; onPressedChanged: if (!pressed) chat.follow = chat.atYEnd }
                    onMovementEnded: follow = atYEnd
                    onContentHeightChanged: if (follow) Qt.callLater(positionViewAtEnd)
                    onHeightChanged: if (follow) Qt.callLater(positionViewAtEnd)
                    delegate: Message {
                        width: Math.min(ListView.view.width - Theme.px(12), Theme.column)
                        anchors.horizontalCenter: parent ? parent.horizontalCenter : undefined
                    }
                }
                Connections { target: Backend.messages; function onModelReset() { chat.follow = true; Qt.callLater(chat.positionViewAtEnd) } }
                Column {
                    anchors.centerIn: parent
                    width: Math.min(parent.width - Theme.px(60), Theme.px(460))
                    spacing: Theme.px(14)
                    visible: chat.count === 0
                    Text {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.Wrap
                        color: Theme.text
                        font.pixelSize: Theme.px(20)
                        text: root.talk ? "คุยเรื่องอะไรดี" : !root.s.workspace ? "เลือกโฟลเดอร์โปรเจกต์ก่อน" : root.s.mode === "code" ? "อยากให้แก้หรือเขียนอะไร" : "อยากได้อะไรตอนตื่นมา"
                    }
                    Text {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.Wrap
                        color: Theme.muted
                        text: root.talk ? "ถามหรือคุยได้ทุกเรื่อง" + (root.s.draw === "ready" && root.s.can_draw ? " และสั่งสร้างภาพได้" : "") + " AI ทำงานในเครื่องนี้ " + (root.s.web ? "และค้นเว็บได้" : "ไม่ใช้เน็ต จึงไม่รู้ข่าวล่าสุด") + " มองไม่เห็นไฟล์ของคุณ" :
                              root.s.mode === "code" ? "สั่งทีละงาน AI แก้ไฟล์และรันคำสั่ง" + (root.s.free ? "ได้ทั้งเครื่อง" : "ในโฟลเดอร์ที่เลือก") + "เองโดยไม่ถาม ไม่ถูกใจกดย้อนได้" :
                              "บอกสิ่งที่อยากได้ในช่องข้างล่าง ให้ AI แตกงาน ดูรายการ แล้วกดเริ่มทำ ทิ้งไว้ข้ามคืนได้"
                    }
                    AppButton {
                        anchors.horizontalCenter: parent.horizontalCenter
                        visible: !root.s.workspace
                        label: "เลือกโฟลเดอร์"
                        onClicked: folderDialog.open()
                    }
                }
            }

            OpencodeCard { Layout.fillWidth: true; Layout.maximumWidth: Theme.column; Layout.alignment: Qt.AlignHCenter; Layout.leftMargin: Theme.px(16); Layout.rightMargin: Theme.px(16); Layout.bottomMargin: Theme.px(8) }
            NightPanel { visible: root.s.mode === "night"; windowHeight: root.height; Layout.fillWidth: true; Layout.maximumWidth: Theme.column; Layout.alignment: Qt.AlignHCenter; Layout.leftMargin: Theme.px(16); Layout.rightMargin: Theme.px(16); Layout.bottomMargin: 2 }

            // ----- question -----
            RowLayout {
                visible: root.s.images.length > 0
                Layout.leftMargin: Theme.px(18)
                Layout.bottomMargin: Theme.px(6)
                spacing: Theme.px(8)
                Text { text: "แนบรูป " + root.s.images.length + " รูป"; color: root.s.can_see ? Theme.text : Theme.warning }
                AppButton { implicitHeight: Theme.px(26); kind: "ghost"; label: "เอาออก"; font.pixelSize: Theme.smallSize; onClicked: Backend.clearImages() }
            }
            RowLayout {
                visible: root.s.mode !== "night"
                Layout.fillWidth: true
                Layout.maximumWidth: Theme.column
                Layout.alignment: Qt.AlignHCenter
                Layout.leftMargin: Theme.px(16)
                Layout.rightMargin: Theme.px(16)
                spacing: Theme.px(8)
                AppButton {
                    Layout.alignment: Qt.AlignBottom
                    implicitHeight: Theme.px(44)
                    visible: root.talk
                    kind: "neutral"
                    label: "แนบรูป"
                    enabled: !!root.s.workspace && !root.s.busy
                    onClicked: imageDialog.open()
                    ToolTip.visible: hovered
                    ToolTip.delay: 500
                    ToolTip.text: "แนบรูป หรือกด Ctrl+V ในช่องพิมพ์เพื่อวางภาพหน้าจอ"
                }
                ScrollView {
                    Layout.fillWidth: true
                    Layout.preferredHeight: Math.min(Math.max(input.implicitHeight, Theme.px(44)), Theme.px(180))
                    background: Rectangle { color: Theme.input; radius: Theme.px(10); border.color: input.activeFocus ? Theme.accent : Theme.border }
                    TextArea {
                        id: input
                        ContextMenu.menu: TextMenu { target: input; pasteFirst: Backend.pasteImage }
                        objectName: "questionInput"
                        padding: Theme.px(12)
                        focus: true
                        enabled: !!root.s.workspace
                        placeholderText: root.talk ? "พิมพ์ข้อความ  (Enter ส่ง, Shift+Enter ขึ้นบรรทัดใหม่)" : "พิมพ์งานที่อยากให้ทำ  (Enter ส่ง, Shift+Enter ขึ้นบรรทัดใหม่)"
                        placeholderTextColor: "#6B7482"
                        textFormat: TextEdit.PlainText
                        wrapMode: TextEdit.Wrap
                        color: Theme.text
                        selectionColor: Theme.accentHover
                        font.pixelSize: Theme.boldSize
                        background: null
                        Keys.onPressed: function(event) {
                            if (event.matches(StandardKey.Paste) && Backend.pasteImage()) { event.accepted = true; return }
                            if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && !(event.modifiers & Qt.ShiftModifier)) {
                                event.accepted = true
                                root.send()
                            }
                        }
                    }
                }
                AppButton {
                    objectName: "sendButton"
                    Layout.alignment: Qt.AlignBottom
                    implicitHeight: Theme.px(44)
                    implicitWidth: Theme.px(80)
                    kind: root.s.busy ? "danger" : "primary"
                    label: root.s.busy ? "หยุด" : "ส่ง"
                    enabled: root.s.busy || (!!root.s.workspace && (input.text.trim().length > 0 || root.s.images.length > 0))
                    onClicked: if (root.s.busy) Backend.stop(); else root.send()
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.leftMargin: Theme.px(18)
                Layout.rightMargin: Theme.px(18)
                Layout.topMargin: Theme.px(6)
                Layout.bottomMargin: Theme.px(10)
                Text { Layout.fillWidth: true; text: root.s.status; textFormat: Text.PlainText; elide: Text.ElideRight
                       color: root.s.online ? Theme.muted : Theme.warning; font.pixelSize: Theme.smallSize }
                Text { text: root.s.stats; color: Theme.muted; font.pixelSize: Theme.smallSize }
            }
        }

        Editor {
            id: editor
            visible: !!root.s.file
            SplitView.preferredWidth: Theme.px(480)
            SplitView.minimumWidth: Theme.px(280)
            onCloseRequested: root.leaveFile(function() { Backend.closeFile() })
            onReloadRequested: root.leaveFile(function() { Backend.openFile(root.s.file) })
        }
    }
}
