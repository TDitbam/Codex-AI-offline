import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import CodexOffline

// Button with a panel: making pictures on this PC, and the one-time download it needs.
AppButton {
    id: button
    readonly property var s: Backend.state
    readonly property string now: s.draw    // ready | model | loading | engine
    property bool wasOpen: false    // the press that closes the panel must not open it again
    objectName: "imageButton"
    kind: now === "ready" ? "success" : "neutral"
    label: (now === "loading" ? "สร้างรูป: โหลด " + s.draw_percent + "%" : "สร้างรูป") + " ▾"
    onPressed: wasOpen = panel.visible
    onClicked: if (wasOpen) panel.close(); else { Backend.refreshDraw(); panel.open() }

    Popup {
        id: panel
        objectName: "imagePanel"
        y: button.height + 6
        width: 400
        margins: 8
        padding: 16
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
        background: Rectangle { color: Theme.surface; border.color: Theme.border; radius: Theme.radius }
        contentItem: ColumnLayout {
            spacing: 10
            Text {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: Theme.text
                text: button.now === "ready" ? "พร้อมใช้ พิมพ์ในแชททั่วไปว่าอยากได้รูปอะไร หรือใช้ /image ตามด้วยรูปที่อยากได้"
                    : button.now === "engine" ? "ยังไม่ได้ลงตัวสร้างรูป เปิดตัวติดตั้งอีกครั้ง แล้วเลือก \"ตัวสร้างรูป\""
                    : button.now === "loading" ? "กำลังดาวน์โหลดโมเดล ใช้โปรแกรมต่อได้ ถ้าหยุด จะโหลดต่อจากเดิมได้"
                    : "ต้องดาวน์โหลดโมเดล Z-Image-Turbo หนึ่งครั้ง (ทั้งชุด " + button.s.draw_size + " GB จาก Hugging Face) จากนั้นสร้างรูปได้โดยไม่ใช้เน็ต"
            }
            ProgressBar { Layout.fillWidth: true; visible: button.now === "loading"; from: 0; to: 100; value: button.s.draw_percent }
            Text { visible: text.length > 0; Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.warning; font.pixelSize: Theme.smallSize
                   text: button.s.draw_note; textFormat: Text.PlainText }
            AppButton { Layout.fillWidth: true; implicitHeight: 34; visible: button.now === "model"; label: "ดาวน์โหลดโมเดล"; onClicked: Backend.downloadImages() }
            AppButton { Layout.fillWidth: true; implicitHeight: 34; visible: button.now === "loading"; kind: "danger"; label: "หยุดดาวน์โหลด"; onClicked: Backend.stopDownload() }
            AppButton { Layout.fillWidth: true; implicitHeight: 34; visible: button.now === "ready"; kind: "neutral"; label: "เปิดโฟลเดอร์รูป"; onClicked: Backend.openPicture("") }
            Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.muted; font.pixelSize: Theme.smallSize
                   text: "ตอนสร้างรูป โปรแกรมพักโมเดลแชทชั่วคราวเพื่อคืนแรมการ์ดจอ คำตอบถัดไปจึงเริ่มช้ากว่าปกติ" }
        }
    }
}
