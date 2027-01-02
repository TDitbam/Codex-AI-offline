import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import CodexOffline

// Button with a panel: making pictures on this PC, and the one-time download it needs.
AppButton {
    id: button
    readonly property var s: Backend.state
    readonly property string now: s.draw    // ready | missing | loading
    property bool wasOpen: false    // the press that closes the panel must not open it again
    objectName: "imageButton"
    kind: now === "ready" ? "success" : "neutral"
    label: (now === "ready" ? "สร้างภาพ: พร้อม" : now === "loading" ? "สร้างภาพ: โหลด " + s.draw_percent + "%" : "สร้างภาพ") + " ▾"
    onPressed: wasOpen = panel.visible
    onClicked: if (wasOpen) panel.close(); else { Backend.refreshDraw(); panel.open() }

    Popup {
        id: panel
        objectName: "imagePanel"
        y: button.height + Theme.px(6)
        width: Theme.px(400)
        margins: Theme.px(8)
        padding: Theme.px(16)
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
        background: Rectangle { color: Theme.surface; border.color: Theme.border; radius: Theme.radius }
        contentItem: ColumnLayout {
            spacing: Theme.px(10)
            Text {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: Theme.text
                text: button.now === "ready" ? "พร้อมใช้ พิมพ์ในแชทว่าอยากได้ภาพอะไร เช่น \"วาดแมวส้มนั่งริมหน้าต่างตอนฝนตก\""
                    : button.now === "loading" ? "กำลังดาวน์โหลด ใช้โปรแกรมต่อได้ ถ้าหยุด จะโหลดต่อจากเดิมได้"
                    : "ต้องดาวน์โหลดตัวสร้างภาพหนึ่งครั้ง (" + button.s.draw_size + " จาก GitHub และ Hugging Face) จากนั้นสร้างภาพในเครื่องได้โดยไม่ใช้เน็ต"
            }
            Text { visible: button.now === "ready" && !button.s.can_draw; Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.warning; font.pixelSize: Theme.smallSize
                   text: "โมเดลแชทที่เลือกอยู่สั่งสร้างภาพไม่ได้ เลือกโมเดลที่ใช้เครื่องมือได้ เช่น qwen3.5:4b" }
            ProgressBar { Layout.fillWidth: true; visible: button.now === "loading"; from: 0; to: 100; value: button.s.draw_percent }
            Text { visible: text.length > 0; Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.warning; font.pixelSize: Theme.smallSize
                   text: button.s.draw_note; textFormat: Text.PlainText }
            AppButton { objectName: "imageGet"; Layout.fillWidth: true; implicitHeight: Theme.px(34); visible: button.now === "missing"; label: "ดาวน์โหลด"; onClicked: Backend.downloadImages() }
            AppButton { Layout.fillWidth: true; implicitHeight: Theme.px(34); visible: button.now === "loading"; kind: "danger"; label: "หยุดดาวน์โหลด"; onClicked: Backend.stopImages() }
            AppButton { Layout.fillWidth: true; implicitHeight: Theme.px(34); visible: button.now === "ready"; kind: "neutral"; label: "เปิดโฟลเดอร์ภาพ"; onClicked: Backend.openPicture("") }
            Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.muted; font.pixelSize: Theme.smallSize
                   text: "ภาพเก็บใน Pictures\\Codex AI Offline ตอนสร้างภาพ โปรแกรมพักโมเดลแชทเพื่อคืนแรมการ์ดจอ คำตอบถัดไปจึงเริ่มช้ากว่าปกติ" }
        }
    }
}
