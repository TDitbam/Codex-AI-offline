import QtQuick
import QtQuick.Controls.Basic

Switch {
    id: control
    property string label: ""
    text: label
    font.family: Theme.fontFamily
    font.pixelSize: Theme.bodySize
    spacing: Theme.px(10)
    indicator: Rectangle {
        implicitWidth: Theme.px(40)
        implicitHeight: Theme.px(20)
        x: control.leftPadding
        y: (control.height - height) / 2
        radius: Theme.px(10)
        color: control.checked ? Theme.accent : Theme.surfaceHover
        opacity: control.enabled ? 1 : 0.45
        border.color: control.checked ? Theme.accent : Theme.border
        Rectangle {
            width: Theme.px(14); height: Theme.px(14); radius: Theme.px(7)
            y: Theme.px(3)
            x: control.checked ? parent.width - width - Theme.px(3) : Theme.px(3)
            color: Theme.text
            Behavior on x { NumberAnimation { duration: 120 } }
        }
    }
    contentItem: Text {
        text: control.text
        font: control.font
        color: control.enabled ? Theme.text : Theme.muted
        verticalAlignment: Text.AlignVCenter
        leftPadding: control.indicator.width + (control.text.length ? control.spacing : 0)
        wrapMode: Text.WordWrap
    }
}
