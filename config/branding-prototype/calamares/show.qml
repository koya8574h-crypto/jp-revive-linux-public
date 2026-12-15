import QtQuick

Rectangle {
    color: "#102537"

    Column {
        width: parent.width - 48
        anchors.centerIn: parent
        spacing: 16

        Image {
            anchors.horizontalCenter: parent.horizontalCenter
            width: 64
            height: 64
            source: "mark.png"
        }

        Text {
            width: parent.width
            text: "JP Revive"
            color: "#F1F5F9"
            font.pixelSize: 31
            font.bold: true
            horizontalAlignment: Text.AlignHCenter
        }

        Text {
            width: parent.width
            text: "インストールが完了するまでお待ちください。"
            color: "#B7CCD7"
            font.pixelSize: 17
            wrapMode: Text.Wrap
            horizontalAlignment: Text.AlignHCenter
        }
    }
}
