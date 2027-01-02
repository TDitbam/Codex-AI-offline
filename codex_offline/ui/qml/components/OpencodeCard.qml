import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import CodexOffline

// Shown in the two modes for code until opencode was downloaded once.
Rectangle {
    id: card
    readonly property var s: Backend.state
    visible: s.mode !== "chat" && s.opencode !== "ready"
    implicitHeight: body.implicitHeight + Theme.px(28)
    radius: Theme.radius
    color: Theme.surface
    border.color: Theme.warning

    ColumnLayout {
        id: body
        x: Theme.px(14); y: Theme.px(14)
        width: parent.width - Theme.px(28)
        spacing: Theme.px(8)
        Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.text; font.bold: true; text: "ต้องมี opencode ก่อน (ดาวน์โหลดครั้งเดียว 126 MB จาก GitHub)" }
        Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.muted; font.pixelSize: Theme.smallSize
               text: "เป็นตัวลงมือเขียนโค้ด ใช้โมเดลในเครื่องของคุณ ต่อเน็ตเองไม่ได้ ค้นเว็บได้เฉพาะผ่านโปรแกรมนี้เมื่อเปิดค้นเว็บ" }
        ProgressBar { Layout.fillWidth: true; visible: card.s.opencode === "loading"; from: 0; to: 100; value: card.s.opencode_percent }
        Text { visible: text.length > 0; Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.warning; font.pixelSize: Theme.smallSize; text: card.s.opencode_note; textFormat: Text.PlainText }
        AppButton { objectName: "opencodeGet"; visible: card.s.opencode === "missing"; label: "ดาวน์โหลด opencode"; onClicked: Backend.downloadOpencode() }
        AppButton { visible: card.s.opencode === "loading"; kind: "danger"; label: "หยุดดาวน์โหลด (" + card.s.opencode_percent + "%)"; onClicked: Backend.stopDownload() }
    }
}
