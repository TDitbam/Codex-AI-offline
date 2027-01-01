import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import CodexOffline

// Button with a panel: rules file, work log and automatic tests of this project.
AppButton {
    id: button
    readonly property var s: Backend.state
    property bool wasOpen: false    // the press that closes the panel must not open it again
    signal openRules()
    signal openLog(bool memory)
    objectName: "projectButton"
    kind: s.test_on ? "success" : "neutral"
    label: "โปรเจกต์ ▾"
    enabled: !!s.workspace && !s.busy
    onPressed: wasOpen = panel.visible
    onClicked: wasOpen ? panel.close() : panel.open()

    component Heading: Text { Layout.fillWidth: true; color: Theme.text; font.bold: true }
    component Line: Rectangle { Layout.fillWidth: true; Layout.topMargin: 6; Layout.bottomMargin: 6; implicitHeight: 1; color: Theme.border }
    component HookField: TextField {
        Layout.fillWidth: true
        implicitHeight: 34
        placeholderTextColor: "#6B7482"
        color: Theme.text
        font.family: Theme.monoFamily
        font.pixelSize: Theme.smallSize
        background: Rectangle { color: Theme.input; radius: 8; border.color: parent.activeFocus ? Theme.accent : Theme.border }
    }
    component Note: Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.muted; font.pixelSize: Theme.smallSize }

    Popup {
        id: panel
        objectName: "projectPanel"
        y: button.height + 6
        width: 440
        margins: 8
        height: Math.min(implicitHeight, (button.Window.window ? button.Window.window.height : 800) - 16)
        padding: 16
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
        background: Rectangle { color: Theme.surface; border.color: Theme.border; radius: Theme.radius }
        onAboutToShow: { Backend.refreshProject(); command.text = button.s.test_command || button.s.test_suggestion }
        onAboutToHide: Backend.setTest(command.text, button.s.test_on)
        contentItem: Flickable {
            implicitHeight: body.implicitHeight
            contentHeight: body.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
          ColumnLayout {
            id: body
            width: parent.width
            spacing: 8
            Heading { text: "ไฟล์กติกา" }
            Note {
                text: button.s.rules ? "AI อ่าน " + button.s.rules + " ทุกครั้งก่อนทำงาน"
                                     : "ยังไม่มี สร้าง CODEX.md เพื่อบอกกติกาที่ AI ต้องทำตามในโปรเจกต์นี้"
            }
            AppButton {
                Layout.fillWidth: true
                implicitHeight: 32
                kind: "neutral"
                label: button.s.rules ? "เปิดไฟล์กติกา" : "สร้างไฟล์กติกา"
                onClicked: { panel.close(); button.openRules() }
            }
            Line {}
            Heading { text: "บันทึกงานและความจำ" }
            AppSwitch {
                objectName: "logSwitch"
                label: "บันทึกทุกงานลงโฟลเดอร์ ai-log"
                checked: button.s.log_on
                onToggled: Backend.setLog(checked)
            }
            Note { text: "แชทใหม่จะอ่านความจำและงานล่าสุดก่อนเริ่ม ปิดรหัสและข้อมูลส่วนตัวที่รู้จักให้อัตโนมัติ แต่ควรอ่านทวนก่อนอัปโหลด GitHub" }
            RowLayout {
                spacing: 8
                AppButton { Layout.fillWidth: true; implicitHeight: 32; kind: "neutral"; label: "เปิดบันทึกล่าสุด"; enabled: !!button.s.log_file; onClicked: { panel.close(); button.openLog(false) } }
                AppButton { Layout.fillWidth: true; implicitHeight: 32; kind: "neutral"; label: "เปิดความจำ"; onClicked: { panel.close(); button.openLog(true) } }
            }
            Line {}
            Heading { text: "คำสั่งอัตโนมัติ (hooks)" }
            HookField { id: hookEdit; objectName: "hookEdit"; placeholderText: "หลังแก้แต่ละไฟล์ เช่น ruff format {file}"; text: button.s.hook_edit; onEditingFinished: Backend.setHooks(hookEdit.text, hookDone.text) }
            HookField { id: hookDone; objectName: "hookDone"; placeholderText: "เมื่องานที่แก้ไฟล์เสร็จ เช่น npm run build"; text: button.s.hook_done; onEditingFinished: Backend.setHooks(hookEdit.text, hookDone.text) }
            Note { text: "คำสั่งของคุณเองสองช่องนี้รันโดยไม่ถาม ใส่เฉพาะคำสั่งที่ไว้ใจ" }
            Line {}
            RowLayout {
                spacing: 8
                AppSwitch { objectName: "mcpSwitch"; label: "เครื่องมือ MCP"; checked: button.s.mcp; onToggled: Backend.setSetting("mcp", checked) }
                Item { Layout.fillWidth: true }
                AppButton { implicitHeight: 32; kind: "neutral"; label: "แก้ mcp.json"; onClicked: Backend.openMcp() }
            }
            Note { text: button.s.mcp_note || "ต่อเครื่องมือของโปรแกรมอื่นให้ AI ใช้ ถามก่อนทุกครั้ง บางตัวใช้เน็ต" }
            Note { text: button.s.embedder ? "ค้นโค้ดตามความหมาย: ใช้ " + button.s.embedder : "ค้นโค้ดตามความหมาย: ยังไม่มีโมเดล ลงได้ด้วย ollama pull embeddinggemma" }
            Line {}
            Heading { text: "รันเทสต์หลัง AI แก้ไฟล์" }
            TextField {
                id: command
                objectName: "testCommand"
                Layout.fillWidth: true
                implicitHeight: Theme.controlHeight
                placeholderText: "คำสั่งเทสต์ เช่น python -m unittest"
                placeholderTextColor: "#6B7482"
                color: Theme.text
                selectByMouse: true
                selectionColor: Theme.accentHover
                font.family: Theme.monoFamily
                background: Rectangle { color: Theme.input; radius: 8; border.color: command.activeFocus ? Theme.accent : Theme.border }
            }
            AppSwitch {
                objectName: "testSwitch"
                label: "รันเอง และให้ AI แก้ต่อถ้าไม่ผ่าน"
                enabled: command.text.trim().length > 0
                checked: button.s.test_on
                onToggled: Backend.setTest(command.text, checked)
            }
            Note { text: "ถามอนุญาตหนึ่งครั้งต่องาน จากนั้นแก้แล้วรันซ้ำเองได้ไม่เกิน 3 ครั้ง เทสต์จะรันโค้ดที่ AI เพิ่งแก้ด้วย" }
          }
        }
    }
}
