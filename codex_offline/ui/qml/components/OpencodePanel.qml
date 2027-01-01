import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import CodexOffline

// Button with a panel: opencode does the whole job instead of our own agent.
AppButton {
    id: button
    readonly property var s: Backend.state
    property bool wasOpen: false    // the press that closes the panel must not open it again
    objectName: "opencodeButton"
    kind: s.opencode_on ? "success" : "neutral"
    label: (s.opencode === "loading" ? "opencode: โหลด " + s.opencode_percent + "%" : s.opencode_on ? "opencode: เปิด" : "opencode: ปิด") + " ▾"
    onPressed: wasOpen = panel.visible
    onClicked: wasOpen ? panel.close() : panel.open()

    component Note: Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.muted; font.pixelSize: Theme.smallSize; textFormat: Text.PlainText }

    Popup {
        id: panel
        objectName: "opencodePanel"
        y: button.height + 6
        width: 430
        margins: 8
        padding: 16
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
        background: Rectangle { color: Theme.surface; border.color: Theme.border; radius: Theme.radius }
        contentItem: ColumnLayout {
            spacing: 8
            AppSwitch {
                objectName: "opencodeSwitch"
                label: "ให้ opencode ทำงานแทนทั้งหมด"
                enabled: button.s.opencode === "ready" && !button.s.busy
                checked: button.s.opencode_on
                onToggled: Backend.setSetting("opencode", checked)
            }
            Text {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: Theme.warning
                font.pixelSize: Theme.smallSize
                text: "opencode แก้ไฟล์และรันคำสั่งเองโดยไม่ถาม" + (button.s.is_admin ? " และตอนนี้มีสิทธิ์ admin ด้วย" : "") + " การแก้ไฟล์ในโปรเจกต์ย้อนได้ แต่ผลของคำสั่งที่รันย้อนไม่ได้"
            }
            Note { text: "ใช้โมเดลในเครื่องที่เลือกไว้ด้านบน ไม่ให้ต่อเน็ต จึงติดตั้งแพ็กเกจเพิ่มไม่ได้ และห้ามลบไฟล์ เปลี่ยน Git หรือออกนอกโปรเจกต์ แต่กันโปรแกรมที่ AI เขียนเองได้ไม่ครบ" }
            Note { text: "แชททั่วไป วางแผนอย่างเดียว และข้อความที่แนบรูปยังใช้ตัวเดิม" }
            ProgressBar { Layout.fillWidth: true; visible: button.s.opencode === "loading"; from: 0; to: 100; value: button.s.opencode_percent }
            Text { visible: text.length > 0; Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.warning; font.pixelSize: Theme.smallSize; text: button.s.opencode_note; textFormat: Text.PlainText }
            AppButton { objectName: "opencodeGet"; Layout.fillWidth: true; implicitHeight: 34; visible: button.s.opencode === "missing"; label: "ดาวน์โหลด opencode (126 MB จาก GitHub)"; onClicked: Backend.downloadOpencode() }
            AppButton { Layout.fillWidth: true; implicitHeight: 34; visible: button.s.opencode === "loading"; kind: "danger"; label: "หยุดดาวน์โหลด"; onClicked: Backend.stopOpencodeDownload() }
        }
    }
}
