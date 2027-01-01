import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import CodexOffline

// Button with a panel: use the app from a phone in the same home network.
AppButton {
    id: button
    readonly property var s: Backend.state
    property bool wasOpen: false    // the press that closes the panel must not open it again
    objectName: "remoteButton"
    kind: s.remote_on ? "success" : "neutral"
    label: "มือถือ: " + (s.remote_on ? "เปิด" : "ปิด") + " ▾"
    onPressed: wasOpen = panel.visible
    onClicked: wasOpen ? panel.close() : panel.open()

    component Note: Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.muted; font.pixelSize: Theme.smallSize }

    Popup {
        id: panel
        objectName: "remotePanel"
        y: button.height + 6
        width: 400
        margins: 8
        padding: 16
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
        background: Rectangle { color: Theme.surface; border.color: Theme.border; radius: Theme.radius }
        // A code is accepted only while it can be read here.
        onVisibleChanged: Backend.remotePairing(visible)
        contentItem: ColumnLayout {
            spacing: 8
            AppSwitch {
                id: power
                objectName: "remoteSwitch"
                label: "สั่งงานจากมือถือใน Wi-Fi บ้าน"
                checked: button.s.remote_on
                onToggled: {
                    Backend.setRemote(checked)
                    checked = Qt.binding(function() { return button.s.remote_on })  // the port was taken: back to off
                }
            }
            Note { visible: !!button.s.remote_note; text: button.s.remote_note; color: Theme.warning }
            ColumnLayout {
                visible: button.s.remote_on
                spacing: 8
                Note { text: "1. เปิดที่อยู่นี้ในเบราว์เซอร์ของมือถือ" }
                TextEdit {
                    Layout.fillWidth: true
                    text: button.s.remote_urls.join("\nหรือ ")
                    readOnly: true
                    selectByMouse: true
                    wrapMode: TextEdit.Wrap
                    color: Theme.text
                    font.pixelSize: Theme.sectionSize
                    font.bold: true
                }
                Note { text: "2. ใส่รหัสนี้ (ใช้ได้ครั้งเดียว และเฉพาะตอนเปิดแผงนี้)" }
                Text { objectName: "remoteCode"; text: button.s.remote_code; color: Theme.text; font.pixelSize: 32; font.bold: true; font.letterSpacing: 6 }
                RowLayout {
                    Note { text: "จับคู่แล้ว " + button.s.remote_phones + " เครื่อง" }
                    AppButton { implicitHeight: 30; kind: "neutral"; label: "ยกเลิกทุกเครื่อง"; enabled: button.s.remote_phones > 0; onClicked: Backend.forgetPhones() }
                }
                Note { text: "ถ้ามือถือเปิดไม่ได้: ตั้ง Wi-Fi บ้านใน Windows เป็นเครือข่ายส่วนตัว (Private) และอนุญาตโปรแกรมนี้ในไฟร์วอลล์เฉพาะเครือข่ายส่วนตัว" }
                Note {
                    color: Theme.warning
                    text: "มือถือที่จับคู่แล้วกดอนุญาตให้ AI แก้ไฟล์และรันคำสั่งในคอมได้" + (button.s.is_admin ? " ตอนนี้รวมถึงสิทธิ์ admin" : "")
                          + " ใช้เฉพาะ Wi-Fi บ้านที่ไว้ใจ เพราะข้อมูลไม่ได้เข้ารหัส"
                }
            }
        }
    }
}
