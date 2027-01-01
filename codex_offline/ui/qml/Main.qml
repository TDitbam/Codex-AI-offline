import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import CodexOffline
import "components"

ApplicationWindow {
    id: root
    readonly property var s: Backend.state
    title: (s.workspace_name ? s.workspace_name + " - " : "") + "Codex AI Offline" + (s.is_admin ? " (Admin)" : "")
    width: 1360
    height: 860
    minimumWidth: 900
    minimumHeight: 600
    visible: true
    color: Theme.appBg

    // Runs ``action`` now, or after the user gave up the unsaved text in the editor.
    property var pending: null
    function leaveFile(action) {
        if (s.dirty) { pending = action; unsaved.open() } else action()
    }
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
        padding: 20
        background: Rectangle { color: Theme.surface; radius: Theme.radius; border.color: Theme.border }
        contentItem: ColumnLayout {
            spacing: 16
            Text { text: "ไฟล์ " + root.s.file + " ยังไม่ได้บันทึก"; textFormat: Text.PlainText; color: Theme.text; font.pixelSize: Theme.sectionSize }
            RowLayout {
                spacing: 8
                AppButton { label: "กลับไปแก้ต่อ"; onClicked: { unsaved.close(); Backend.stay() } }
                AppButton { kind: "danger"; label: "ทิ้งที่แก้ไว้"; onClicked: { unsaved.close(); root.pending() } }
            }
        }
    }

    Dialog {
        id: autoRun
        objectName: "autoRunDialog"
        anchors.centerIn: parent
        width: 480
        modal: true
        padding: 20
        background: Rectangle { color: Theme.surface; radius: Theme.radius; border.color: Theme.border }
        contentItem: ColumnLayout {
            spacing: 14
            Text { text: "ให้ AI รันคำสั่งเองโดยไม่ถาม?"; color: Theme.text; font.bold: true; font.pixelSize: Theme.sectionSize }
            Text {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: Theme.text
                text: "คำสั่งทำได้ทุกอย่างที่คุณทำได้ และย้อนกลับไม่ได้ โปรแกรมที่ AI เขียนเองก็จะรันได้ทันที"
            }
            Text {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: Theme.muted
                text: "ยังถามเมื่อเห็นคำสั่งลบไฟล์ git push ใช้เน็ต เปลี่ยนค่า Windows หรือยุ่งกับที่นอกโปรเจกต์ แต่จับได้ไม่ครบทุกแบบ ควรใช้กับโปรเจกต์ที่มี Git หรือสำรองไว้แล้ว"
            }
            Text {
                visible: root.s.is_admin
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: Theme.warning
                text: "ตอนนี้เปิดด้วยสิทธิ์ admin คำสั่งของ AI จะแก้ไฟล์ระบบและการตั้งค่า Windows ได้ด้วย"
            }
            RowLayout {
                spacing: 8
                AppButton { kind: "neutral"; label: "ไม่เปิด"; onClicked: autoRun.close() }
                AppButton { objectName: "autoRunYes"; kind: "danger"; label: "เปิดใช้"; onClicked: { autoRun.close(); Backend.setSetting("auto_run", true) } }
            }
        }
    }

    SplitView {
        anchors.fill: parent
        handle: Rectangle { implicitWidth: 4; color: SplitHandle.hovered ? Theme.accent : Theme.border }

        Sidebar {
            SplitView.preferredWidth: 250
            SplitView.minimumWidth: 180
            onSettings: settings.open()
            onTalk: root.leaveFile(function() { Backend.openTalk() })
            onPickFolder: root.leaveFile(function() { folderDialog.open() })
            onOpenFile: function(path) { root.leaveFile(function() { Backend.openFile(path) }) }
        }

        ColumnLayout {
            SplitView.fillWidth: true
            SplitView.minimumWidth: 420
            spacing: 0

            // ----- top bar -----
            Flow {
                Layout.fillWidth: true
                Layout.margins: 12
                spacing: 10
                AppComboBox {
                    width: 190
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
                AppSwitch {
                    height: Theme.controlHeight
                    label: "วางแผนอย่างเดียว"
                    visible: !root.s.talk
                    checked: root.s.plan_only
                    enabled: !root.s.busy
                    onToggled: Backend.setSetting("plan_only", checked)
                    ToolTip.visible: hovered
                    ToolTip.delay: 500
                    ToolTip.text: "AI อ่านโค้ดและเสนอแผน แต่แก้ไฟล์และรันคำสั่งไม่ได้"
                }
                AppSwitch {
                    height: Theme.controlHeight
                    label: "แก้ไฟล์โดยไม่ต้องถาม"
                    visible: !root.s.talk && !root.s.opencode_on
                    checked: root.s.auto_edit
                    enabled: !root.s.busy
                    onToggled: Backend.setSetting("auto_edit", checked)
                }
                AppSwitch {
                    objectName: "autoRunSwitch"
                    height: Theme.controlHeight
                    label: "รันคำสั่งโดยไม่ต้องถาม"
                    visible: !root.s.talk && !root.s.opencode_on
                    checked: root.s.auto_run
                    onToggled: {        // also while the AI works: off counts from the next command
                        if (checked) autoRun.open(); else Backend.setSetting("auto_run", false)
                        checked = Qt.binding(function() { return root.s.auto_run })
                    }
                    ToolTip.visible: hovered
                    ToolTip.delay: 500
                    ToolTip.text: "คำสั่งเสี่ยง เช่น ลบไฟล์ git push หรือใช้เน็ต ยังถามเหมือนเดิม\nปิดกลางงานได้ มีผลตั้งแต่คำสั่งถัดไป"
                }
                OpencodePanel { visible: !root.s.talk }
                ImagePanel {}
                WebPanel {}
                LibraryPanel {}
                LoopPanel { visible: !root.s.talk }
                ProjectPanel {
                    visible: !root.s.talk
                    onOpenRules: root.leaveFile(function() { Backend.openRules() })
                    onOpenLog: function(memory) { root.leaveFile(function() { Backend.openLog(memory) }) }
                }
                RemotePanel {}
                SystemTts {}
                AppButton { kind: "ghost"; label: "ย้อนการแก้ล่าสุด"; visible: !root.s.talk; enabled: root.s.can_undo && !root.s.busy; onClicked: Backend.undo() }
                AppButton { kind: "ghost"; label: "ย้อนทั้งงาน (" + root.s.undo_count + ")"; visible: root.s.undo_count > 1; enabled: !root.s.busy; onClicked: Backend.undoTask() }
                AppButton { kind: "cyan"; label: "เปิด Ollama"; visible: !root.s.online; onClicked: Backend.startOllama() }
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
                    anchors.margins: 16
                    clip: true
                    spacing: 12
                    cacheBuffer: 2000
                    model: Backend.messages
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar { id: bar; onPressedChanged: if (!pressed) chat.follow = chat.atYEnd }
                    onMovementEnded: follow = atYEnd
                    onContentHeightChanged: if (follow) Qt.callLater(positionViewAtEnd)
                    onHeightChanged: if (follow) Qt.callLater(positionViewAtEnd)
                    delegate: Message { width: ListView.view.width - 12 }
                }
                Connections { target: Backend.messages; function onModelReset() { chat.follow = true; Qt.callLater(chat.positionViewAtEnd) } }
                Column {
                    anchors.centerIn: parent
                    width: Math.min(parent.width - 60, 460)
                    spacing: 14
                    visible: chat.count === 0
                    Text {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.Wrap
                        color: Theme.text
                        font.pixelSize: 20
                        text: root.s.talk ? "คุยเรื่องอะไรดี" : root.s.workspace ? "อยากให้ช่วยเขียนอะไร" : "เริ่มจากเลือกโฟลเดอร์โปรเจกต์"
                    }
                    Text {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.Wrap
                        color: Theme.muted
                        text: root.s.talk ? "ถามหรือคุยได้ทุกเรื่อง AI ทำงานในเครื่องนี้ " + (root.s.web ? "และค้นเว็บได้" : "ไม่ใช้เน็ต จึงไม่รู้ข่าวล่าสุด") + " มองไม่เห็นไฟล์ของคุณ" + (root.s.draw === "ready" ? " อยากได้รูปก็พิมพ์บอกได้เลย" : "") :
                              "AI ทำงานในเครื่องนี้ผ่าน Ollama อ่านและแก้ไฟล์ได้เฉพาะในโฟลเดอร์ที่เลือก และถามก่อนแก้ไฟล์หรือรันคำสั่ง"
                    }
                    AppButton {
                        anchors.horizontalCenter: parent.horizontalCenter
                        visible: !root.s.workspace
                        label: "เลือกโฟลเดอร์"
                        onClicked: folderDialog.open()
                    }
                    AppButton {
                        anchors.horizontalCenter: parent.horizontalCenter
                        visible: !root.s.workspace
                        kind: "neutral"
                        label: "แชททั่วไป"
                        onClicked: Backend.openTalk()
                    }
                }
            }

            PlanCard { Layout.fillWidth: true; Layout.leftMargin: 16; Layout.rightMargin: 16; Layout.bottomMargin: 8 }
            PermissionCard { Layout.fillWidth: true; Layout.leftMargin: 16; Layout.rightMargin: 16; Layout.bottomMargin: 8 }

            // ----- question -----
            Rectangle {
                objectName: "suggestions"
                readonly property var found: input.activeFocus ? input.found : []
                visible: found.length > 0
                Layout.fillWidth: true
                Layout.leftMargin: 16
                Layout.rightMargin: 16
                Layout.bottomMargin: 6
                implicitHeight: Math.min(choices.contentHeight, 220) + 8
                radius: Theme.radiusSmall
                color: Theme.surface
                border.color: Theme.border
                ListView {
                    id: choices
                    anchors.fill: parent
                    anchors.margins: 4
                    clip: true
                    model: parent.found
                    ScrollBar.vertical: ScrollBar {}
                    delegate: Rectangle {
                        id: choice
                        required property var modelData
                        required property int index
                        width: ListView.view.width
                        height: 28
                        radius: 6
                        color: over.hovered || index === 0 ? Theme.surfaceHover : "transparent"
                        HoverHandler { id: over }
                        TapHandler { gesturePolicy: TapHandler.ReleaseWithinBounds; onTapped: input.take(choice.modelData.text) }
                        Text { x: 10; height: parent.height; width: parent.width - 20; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight
                               text: choice.modelData.label + (choice.index === 0 ? "   (Tab)" : ""); textFormat: Text.PlainText; color: Theme.text }
                    }
                }
            }
            RowLayout {
                visible: root.s.images.length > 0
                Layout.leftMargin: 18
                Layout.bottomMargin: 6
                spacing: 8
                Text { text: "แนบรูป " + root.s.images.length + " รูป"; color: root.s.can_see ? Theme.text : Theme.warning }
                AppButton { implicitHeight: 26; kind: "ghost"; label: "เอาออก"; font.pixelSize: Theme.smallSize; onClicked: Backend.clearImages() }
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.leftMargin: 16
                Layout.rightMargin: 16
                spacing: 8
                AppButton {
                    Layout.alignment: Qt.AlignBottom
                    implicitHeight: 44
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
                    Layout.preferredHeight: Math.min(Math.max(input.implicitHeight, 44), 180)
                    background: Rectangle { color: Theme.input; radius: 10; border.color: input.activeFocus ? Theme.accent : Theme.border }
                    TextArea {
                        id: input
                        objectName: "questionInput"
                        property var found: []
                        function take(text) { input.text = text; cursorPosition = length; forceActiveFocus() }
                        onTextChanged: found = Backend.suggest(text)
                        padding: 12
                        focus: true
                        enabled: !!root.s.workspace
                        placeholderText: root.s.talk ? "พิมพ์ข้อความ  (Enter ส่ง, Shift+Enter ขึ้นบรรทัดใหม่)" : "พิมพ์งานที่อยากให้ทำ  (Enter ส่ง, Shift+Enter ขึ้นบรรทัดใหม่, / คำสั่ง, @ แนบไฟล์)"
                        placeholderTextColor: "#6B7482"
                        textFormat: TextEdit.PlainText
                        wrapMode: TextEdit.Wrap
                        color: Theme.text
                        selectionColor: Theme.accentHover
                        font.pixelSize: Theme.boldSize
                        background: null
                        Keys.onPressed: function(event) {
                            if (event.key === Qt.Key_Tab && found.length) { event.accepted = true; take(found[0].text); return }
                            if (event.key === Qt.Key_Escape && found.length) { event.accepted = true; found = []; return }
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
                    implicitHeight: 44
                    implicitWidth: 80
                    kind: root.s.busy ? "danger" : "primary"
                    label: root.s.busy ? "หยุด" : "ส่ง"
                    enabled: root.s.busy || (!!root.s.workspace && (input.text.trim().length > 0 || root.s.images.length > 0))
                    onClicked: if (root.s.busy) Backend.stop(); else root.send()
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.leftMargin: 18
                Layout.rightMargin: 18
                Layout.topMargin: 6
                Layout.bottomMargin: 10
                Text { Layout.fillWidth: true; text: root.s.status; textFormat: Text.PlainText; elide: Text.ElideRight
                       color: root.s.online ? Theme.muted : Theme.warning; font.pixelSize: Theme.smallSize }
                Text { text: root.s.stats; color: Theme.muted; font.pixelSize: Theme.smallSize }
            }
        }

        Editor {
            id: editor
            visible: !!root.s.file
            SplitView.preferredWidth: 480
            SplitView.minimumWidth: 280
            onCloseRequested: root.leaveFile(function() { Backend.closeFile() })
            onReloadRequested: root.leaveFile(function() { Backend.openFile(root.s.file) })
        }
    }
}
