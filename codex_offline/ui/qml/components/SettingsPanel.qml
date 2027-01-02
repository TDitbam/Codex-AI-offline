import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import CodexOffline

// Settings of the whole app: version and updates, Ollama, rights, where the data is.
Popup {
    id: panel
    readonly property var s: Backend.state
    objectName: "settingsPanel"
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(Theme.px(560), parent ? parent.width - Theme.px(40) : Theme.px(560))
    height: Math.min(content.implicitHeight + Theme.px(92), parent ? parent.height - Theme.px(40) : Theme.px(600))
    modal: true
    padding: 0
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    background: Rectangle { color: Theme.surface; border.color: Theme.border; radius: Theme.radius }
    onAboutToShow: address.text = s.url

    component Note: Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.muted; font.pixelSize: Theme.smallSize; textFormat: Text.PlainText }
    component Title: Text { Layout.fillWidth: true; color: Theme.text; font.bold: true; font.pixelSize: Theme.boldSize }
    component Line: Rectangle { Layout.fillWidth: true; Layout.topMargin: Theme.px(6); Layout.bottomMargin: Theme.px(6); implicitHeight: 1; color: Theme.border }

    contentItem: ColumnLayout {
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.margins: Theme.px(20)
            Layout.bottomMargin: Theme.px(12)
            Text { Layout.fillWidth: true; text: "ตั้งค่า"; color: Theme.text; font.bold: true; font.pixelSize: Theme.px(20) }
            AppButton { objectName: "settingsClose"; kind: "ghost"; label: "ปิด"; onClicked: panel.close() }
        }
        Flickable {
            id: area
            objectName: "settingsArea"
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: width
            contentHeight: content.implicitHeight + Theme.px(20)
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}

            ColumnLayout {
                id: content
                x: Theme.px(20)
                width: area.width - Theme.px(40)
                spacing: Theme.px(8)

                // ----- version -----
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.px(12)
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Title { objectName: "versionText"; elide: Text.ElideRight; text: "เวอร์ชัน " + panel.s.version }
                        Note {
                            objectName: "updateNote"
                            color: panel.s.update === "new" ? Theme.styleForeground("success") : panel.s.update === "error" ? Theme.warning : Theme.muted
                            text: panel.s.update_note || "ยังไม่ได้ตรวจอัปเดต"
                        }
                    }
                    AppButton {
                        objectName: "updateButton"
                        kind: panel.s.update === "new" ? "success" : "neutral"
                        label: panel.s.update === "checking" ? "กำลังตรวจ..." : panel.s.update === "new" ? "เปิดหน้าดาวน์โหลด" : "ตรวจอัปเดต"
                        enabled: panel.s.update !== "checking"
                        onClicked: panel.s.update === "new" ? Backend.openUpdate() : Backend.checkUpdate()
                    }
                }
                AppSwitch { objectName: "updateSwitch"; label: "ตรวจอัปเดตเองวันละครั้งตอนเปิดโปรแกรม"; checked: panel.s.update_auto; onToggled: Backend.setSetting("update_auto", checked) }
                Note { text: "การตรวจจะถาม GitHub ว่ามีรุ่นใหม่ไหม ไม่ส่งแชทหรือไฟล์ของคุณ และไม่ดาวน์โหลดหรือติดตั้งเอง" }
                Line {}

                // ----- Ollama -----
                RowLayout {
                    Layout.fillWidth: true
                    Title { text: "Ollama" }
                    Text { text: panel.s.online ? "เชื่อมต่อแล้ว  " + panel.s.models.length + " โมเดล" : "ยังไม่เชื่อมต่อ"
                           color: panel.s.online ? Theme.styleForeground("success") : Theme.warning; font.pixelSize: Theme.smallSize }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.px(8)
                    TextField {
                        id: address
                        ContextMenu.menu: TextMenu { target: address }
                        objectName: "ollamaAddress"
                        Layout.fillWidth: true
                        implicitHeight: Theme.controlHeight
                        enabled: !panel.s.busy
                        color: Theme.text
                        selectionColor: Theme.accentHover
                        background: Rectangle { color: Theme.input; radius: Theme.px(8); border.color: address.activeFocus ? Theme.accent : Theme.border }
                        onAccepted: if (save.enabled) save.clicked()
                    }
                    AppButton {
                        id: save
                        objectName: "ollamaSave"
                        kind: "neutral"
                        label: address.text.trim() === panel.s.url ? "เช็กอีกครั้ง" : "บันทึก"
                        enabled: !panel.s.busy
                        onClicked: { Backend.setOllamaUrl(address.text); if (!panel.s.url_note) address.text = panel.s.url }
                    }
                }
                Note { visible: text.length > 0; color: Theme.warning; text: panel.s.url_note }
                RowLayout {
                    Layout.fillWidth: true
                    Text { Layout.fillWidth: true; text: "ความจำของแชท (Context)"; color: Theme.text }
                    AppComboBox {
                        objectName: "contextBox"
                        Layout.preferredWidth: Theme.px(150)
                        items: panel.s.contexts.map(function(n) { return { key: n, label: n / 1024 + "K" } })
                        currentKey: panel.s.num_ctx
                        enabled: !panel.s.busy
                        onPicked: function(key) { Backend.setSetting("num_ctx", key) }
                    }
                }
                Note { text: "ยิ่งมาก AI ยิ่งจำได้ยาว แต่ใช้แรมการ์ดจอมากขึ้นและช้าลง โหมดเขียนโค้ดใช้ 16K ถึง 32K เสมอ" }
                Line {}

                // ----- size -----
                RowLayout {
                    Layout.fillWidth: true
                    Text { Layout.fillWidth: true; text: "ขนาดตัวหนังสือและปุ่ม"; color: Theme.text }
                    AppComboBox {
                        objectName: "scaleBox"
                        Layout.preferredWidth: Theme.px(150)
                        items: [{ key: 0, label: "ตามขนาดจอ" }].concat([85, 100, 115, 130, 150, 175, 200].map(function(n) { return { key: n, label: n + "%" } }))
                        currentKey: panel.s.ui_scale
                        onPicked: function(key) { Backend.setSetting("ui_scale", key) }
                    }
                }
                Line {}

                // ----- beside the clock -----
                Title { text: "ไอคอนข้างนาฬิกา" }
                AppSwitch { objectName: "traySwitch"; label: "ปิดหน้าต่างแล้วให้ทำงานต่อข้างนาฬิกา"; checked: panel.s.to_tray; onToggled: Backend.setSetting("to_tray", checked) }
                AppSwitch { objectName: "notifySwitch"; label: "แจ้งเตือนเมื่อ AI ทำงานเสร็จหรือมีปัญหา"; checked: panel.s.notify; onToggled: Backend.setSetting("notify", checked) }
                Note { text: "ออกจากโปรแกรมจริงได้โดยคลิกขวาที่ไอคอนข้างนาฬิกา แล้วเลือก \"ออกจากโปรแกรม\"" }
                SystemTts {}
                Line {}

                // ----- keys -----
                Title { text: "คีย์ลัด" }
                Note { text: "กดได้จากทุกโปรแกรมและเกมขณะเปิดโปรแกรมนี้ไว้ รวมถึงตอนอยู่ข้างนาฬิกา โปรแกรมอื่นจะไม่ได้รับคีย์ชุดที่ตั้งไว้" }
                Repeater {
                    model: Backend.keyActions
                    delegate: ColumnLayout {
                        id: row
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 2
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Theme.px(10)
                            Text { Layout.fillWidth: true; text: row.modelData.title; color: Theme.text; elide: Text.ElideRight }
                            HotkeyField {
                                id: field
                                Layout.preferredWidth: Theme.px(250)
                                Layout.fillWidth: false
                                action: row.modelData.key
                                hotkey: panel.s.keys[row.modelData.key] || ""
                                refused: panel.s.keys_refused.indexOf(row.modelData.key) >= 0
                            }
                        }
                        Note { visible: text.length > 0; color: Theme.warning
                               text: field.error || (field.refused ? "โปรแกรมอื่นใช้คีย์ชุดนี้อยู่ เลือกชุดอื่น" : "") }
                    }
                }
                Line {}

                // ----- rights -----
                AppSwitch {
                    id: admin
                    objectName: "adminSwitch"
                    label: "เปิดโปรแกรมด้วยสิทธิ์ admin"
                    checked: panel.s.run_as_admin
                    enabled: !panel.s.busy && !panel.s.dirty
                    onToggled: {
                        Backend.setRunAsAdmin(checked)
                        checked = Qt.binding(function() { return panel.s.run_as_admin })  // refused: back to off
                    }
                }
                Note { text: "เปิดโปรแกรมใหม่ทันที และขอสิทธิ์ทุกครั้งที่เปิด คำสั่งที่ AI รันและโค้ดที่ AI เขียนจะได้สิทธิ์ admin ด้วย" }
                Line {}

                // ----- cloud -----
                AppSwitch { objectName: "cloudSwitch"; label: "ใช้โมเดล cloud ฟรีของ opencode ในโหมดเขียนโค้ด"; checked: panel.s.cloud; enabled: !panel.s.busy && panel.s.opencode === "ready"; onToggled: Backend.setSetting("cloud", checked) }
                Note { color: panel.s.cloud ? Theme.warning : Theme.muted
                       text: "เปิดแล้วโค้ดและไฟล์ที่ AI อ่านจะถูกส่งออกไปนอกเครื่อง บางโมเดลเก็บข้อมูลไปพัฒนาต่อ อย่าเปิดกับงานที่มีรหัสผ่านหรือข้อมูลส่วนตัว ไม่ต้องล็อกอิน แต่มีโควตา และโมเดลฟรีเปลี่ยนได้ตลอด แชทปกติยังใช้โมเดลในเครื่อง" }
                Note { visible: text !== ""; text: panel.s.cloud_note }
                Line {}

                // ----- no rules -----
                AppSwitch { objectName: "freeSwitch"; label: "ไม่จำกัด AI ในโหมดเขียนโค้ด"; checked: panel.s.free; enabled: !panel.s.busy; onToggled: Backend.setSetting("free", checked) }
                Note { color: panel.s.free ? Theme.warning : Theme.muted
                       text: "เปิดแล้ว AI ใช้ได้ทุกคำสั่งโดยไม่ถาม: ลบไฟล์ทั้งเครื่อง แก้และ push Git ลงโปรแกรม ต่อเน็ต ปิดเครื่อง ปุ่มย้อนช่วยได้เฉพาะไฟล์ในโปรเจกต์ โมเดลเล็กพลาดได้ จึงควรสำรองไฟล์สำคัญไว้ก่อน" + (panel.s.is_admin ? " ตอนนี้มีสิทธิ์ admin ด้วย จึงแก้ไฟล์ของ Windows ได้" : "") }
                Line {}

                // ----- data -----
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.px(12)
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Title { text: "แชทและการตั้งค่า" }
                        Note { text: panel.s.data_folder; wrapMode: Text.WrapAnywhere }
                    }
                    AppButton { kind: "neutral"; label: "เปิดโฟลเดอร์"; onClicked: Backend.openDataFolder() }
                }
            }
        }
    }
}
