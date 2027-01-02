import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import CodexOffline

// Button with a panel: lets the AI search the internet and read public pages.
AppButton {
    id: button
    readonly property var s: Backend.state
    property bool wasOpen: false    // the press that closes the panel must not open it again
    objectName: "webButton"
    kind: s.web ? "success" : "neutral"
    label: (s.web ? "ค้นเว็บ: เปิด" : "ค้นเว็บ: ปิด") + " ▾"
    onPressed: wasOpen = panel.visible
    onClicked: wasOpen ? panel.close() : panel.open()

    component Note: Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.muted; font.pixelSize: Theme.smallSize; textFormat: Text.PlainText }

    Popup {
        id: panel
        objectName: "webPanel"
        y: button.height + Theme.px(6)
        width: Theme.px(420)
        margins: Theme.px(8)
        padding: Theme.px(16)
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
        background: Rectangle { color: Theme.surface; border.color: Theme.border; radius: Theme.radius }
        onAboutToHide: key.clear()
        contentItem: ColumnLayout {
            spacing: Theme.px(8)
            AppSwitch { objectName: "webSwitch"; label: "ให้ AI ค้นและอ่านเว็บได้"; checked: button.s.web; enabled: !button.s.busy; onToggled: Backend.setSetting("web", checked) }
            Note { text: (button.s.mode === "chat" ? "AI จะค้นเองเมื่อต้องใช้ข้อมูลใหม่" : "AI ค้นได้ตลอดตอนเขียนโค้ด ใช้ร่วมกันทั้งสองโหมดเขียนโค้ด คำสั่งที่มันรันยังต่อเน็ตไม่ได้") + " คำค้นจะออกจากเครื่องไปที่ Mwmbl, Wikipedia, Hacker News และเว็บข่าว ไม่ต้องสมัครอะไร" }
            Note { text: "เว็บที่ต้องล็อกอินหรือไม่ให้โปรแกรมเปิดจะอ่านไม่ได้ ข้อมูลบนเว็บอาจผิด กดลิงก์ที่มาเพื่อตรวจได้" }
            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.border }
            Text { color: Theme.text; font.bold: true; text: "เพิ่มตัวค้นของ Ollama (ไม่ใส่ก็ได้)" }
            Note { text: button.s.web_key ? "ใส่คีย์แล้ว คำค้นจะไปที่ ollama.com ด้วย" : "ค้นทั้งเว็บได้แม่นขึ้น ใช้บัญชี Ollama ฟรี สร้างคีย์แล้ววางที่นี่ คีย์เก็บแบบเข้ารหัสในเครื่องนี้" }
            TextField {
                id: key
                ContextMenu.menu: TextMenu { target: key; secret: true }
                objectName: "webKey"
                visible: !button.s.web_key
                Layout.fillWidth: true
                implicitHeight: Theme.controlHeight
                echoMode: TextInput.Password
                placeholderText: "API key"
                placeholderTextColor: "#6B7482"
                color: Theme.text
                background: Rectangle { color: Theme.input; radius: Theme.px(8); border.color: key.activeFocus ? Theme.accent : Theme.border }
            }
            RowLayout {
                spacing: Theme.px(8)
                AppButton { visible: !button.s.web_key; Layout.fillWidth: true; implicitHeight: Theme.px(32); kind: "neutral"; label: "เปิดหน้าสร้างคีย์"; onClicked: Backend.openLink("https://ollama.com/settings/keys") }
                AppButton { visible: !button.s.web_key; Layout.fillWidth: true; implicitHeight: Theme.px(32); label: "บันทึกคีย์"; enabled: key.text.trim().length > 0; onClicked: { Backend.setWebKey(key.text); key.clear() } }
                AppButton { visible: button.s.web_key; Layout.fillWidth: true; implicitHeight: Theme.px(32); kind: "neutral"; label: "ลบคีย์"; onClicked: Backend.setWebKey("") }
            }
        }
    }
}
